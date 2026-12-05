#!/usr/bin/env python3
"""Dedupe, standardization and data-quality scoring for the Pellandry demo contacts.

Pure functions over plain dicts (HubSpot-style property dicts). Standard library only.

Match keys (a pair is a duplicate group member if either key matches):
  K1: canonical first name + normalized last name + email domain   (catches email variants, nicknames)
  K2: phone digits + canonical first name + email domain            (catches last-name typos)
Survivor: the record with the most filled fields; ties go to the earliest record.
"""
import re
from collections import defaultdict

REQUIRED = ("email", "firstname", "lastname", "jobtitle", "country")
GENERIC_DOMAINS = {"mailbox-demo.example.com"}  # no company signal -> never used as a match key

STD_COUNTRIES = {"United States", "Canada", "United Kingdom"}
_COUNTRY = {"unitedstates": "United States", "unitedstatesofamerica": "United States",
            "usa": "United States", "us": "United States",
            "canada": "Canada", "ca": "Canada",
            "unitedkingdom": "United Kingdom", "uk": "United Kingdom",
            "greatbritain": "United Kingdom"}
STD_STATES = {"CA", "TX", "NY", "WA", "IL", "MA", "CO", "GA"}
_STATE = {"ca": "CA", "calif": "CA", "california": "CA", "tx": "TX", "tex": "TX", "texas": "TX",
          "ny": "NY", "newyork": "NY", "wa": "WA", "wash": "WA", "washington": "WA",
          "il": "IL", "ill": "IL", "illinois": "IL", "ma": "MA", "mass": "MA",
          "massachusetts": "MA", "co": "CO", "colo": "CO", "colorado": "CO",
          "ga": "GA", "georgia": "GA"}
_TITLES = {
    "VP of Sales": ["Vice President, Sales", "VP Sales", "vp of sales"],
    "Head of RevOps": ["Head of Revenue Operations", "head of revops", "Revenue Ops Head"],
    "Director of Marketing": ["Marketing Director", "Dir. Marketing", "director marketing"],
    "Sales Operations Manager": ["Sales Ops Manager", "Manager, Sales Operations", "sales ops mgr"],
    "Chief Revenue Officer": ["CRO", "Chief Revenue Officer (CRO)", "chief revenue officer"],
    "Demand Generation Manager": ["Demand Gen Manager", "Manager, Demand Generation",
                                  "demand gen mgr"],
}
STD_TITLES = set(_TITLES)
_TITLE = {}
for canon, variants in _TITLES.items():
    _TITLE[re.sub(r"[^a-z]", "", canon.lower())] = canon
    for v in variants:
        _TITLE[re.sub(r"[^a-z]", "", v.lower())] = canon

_NICK = {"jon": "jonathan", "liz": "elizabeth", "mike": "michael", "rob": "robert",
         "will": "william", "kate": "katherine", "chris": "christopher", "alex": "alexander",
         "matt": "matthew", "dan": "daniel", "becca": "rebecca", "sam": "samuel",
         "nick": "nicholas"}
_PHONE_STD = re.compile(r"\+1 \d{3}-555-01\d{2}$")


def _key(s):
    return re.sub(r"[^a-z]", "", (s or "").lower())


def canonical_first(s):
    k = _key(s)
    return _NICK.get(k, k)


def email_domain(email):
    return (email or "").strip().lower().rpartition("@")[2]


def phone_digits(p):
    d = re.sub(r"\D", "", p or "")
    return d[1:] if len(d) == 11 and d.startswith("1") else d


# ---------------------------------------------------------------- standardizers (idempotent)
def std_country(v):
    return _COUNTRY.get(_key(v), (v or "").strip())


def std_state(v):
    return _STATE.get(_key(v), (v or "").strip())


def std_phone(v):
    d = phone_digits(v)
    return f"+1 {d[:3]}-{d[3:6]}-{d[6:]}" if len(d) == 10 else (v or "").strip()


def std_title(v):
    return _TITLE.get(_key(v), (v or "").strip())


def standardize(props):
    out = dict(props)
    out["country"] = std_country(props.get("country"))
    out["state"] = std_state(props.get("state"))
    out["phone"] = std_phone(props.get("phone"))
    out["jobtitle"] = std_title(props.get("jobtitle"))
    return out


# ---------------------------------------------------------------- quality checks
def missing_required(props):
    return [f for f in REQUIRED if not (props.get(f) or "").strip()]


def nonstandard_fields(props):
    bad = []
    c, s, p, t = (props.get(k) or "" for k in ("country", "state", "phone", "jobtitle"))
    if c and c not in STD_COUNTRIES:
        bad.append("country")
    if s and s not in STD_STATES:
        bad.append("state")
    if p and not _PHONE_STD.match(p):
        bad.append("phone")
    if t and t not in STD_TITLES:
        bad.append("jobtitle")
    return bad


# ---------------------------------------------------------------- duplicate detection
def find_duplicate_groups(contacts):
    """contacts: list of dicts with a 'properties' dict. Returns list of index lists (size > 1)."""
    parent = list(range(len(contacts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        parent[find(a)] = find(b)

    k1, k2 = defaultdict(list), defaultdict(list)
    for i, c in enumerate(contacts):
        p = c["properties"]
        dom = email_domain(p.get("email"))
        if not dom or dom in GENERIC_DOMAINS:
            continue
        first = canonical_first(p.get("firstname"))
        last = _key(p.get("lastname"))
        if first and last:
            k1[(first, last, dom)].append(i)
        ph = phone_digits(p.get("phone"))
        if ph and first:
            k2[(ph, first, dom)].append(i)
    for bucket in list(k1.values()) + list(k2.values()):
        for j in bucket[1:]:
            union(bucket[0], j)
    groups = defaultdict(list)
    for i in range(len(contacts)):
        groups[find(i)].append(i)
    return [g for g in groups.values() if len(g) > 1]


def survivor(contacts, group):
    def filled(i):
        return sum(1 for v in contacts[i]["properties"].values() if (v or "").strip())
    return max(group, key=lambda i: (filled(i), -i))


def duplicate_nonsurvivors(contacts):
    out = set()
    for g in find_duplicate_groups(contacts):
        s = survivor(contacts, g)
        out.update(i for i in g if i != s)
    return out


# ---------------------------------------------------------------- flags, score, metrics
def dq_flags(props, is_dup_nonsurvivor=False):
    flags = [f"missing:{f}" for f in missing_required(props)]
    flags += [f"nonstandard:{f}" for f in nonstandard_fields(props)]
    if is_dup_nonsurvivor:
        flags.append("duplicate")
    return ";".join(flags)


def dq_score(props, is_dup_nonsurvivor=False):
    score = 100 - 15 * len(missing_required(props)) - 5 * len(nonstandard_fields(props))
    if is_dup_nonsurvivor:
        score -= 25
    return max(0, score)


def metrics(contacts):
    """Before/after metrics over a list of contact dicts (with 'properties')."""
    n = len(contacts)
    dups = duplicate_nonsurvivors(contacts)
    groups = find_duplicate_groups(contacts)
    cells = n * len(REQUIRED)
    missing = sum(len(missing_required(c["properties"])) for c in contacts)
    nonstd = sum(len(nonstandard_fields(c["properties"])) for c in contacts)
    return {"contacts": n, "duplicate_groups": len(groups), "duplicate_rows": len(dups),
            "duplicate_rate": round(len(dups) / n, 4) if n else 0.0,
            "required_cells": cells, "missing_required_cells": missing,
            "required_completeness": round(1 - missing / cells, 4) if cells else 1.0,
            "nonstandard_cells": nonstd}
