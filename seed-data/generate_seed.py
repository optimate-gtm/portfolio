#!/usr/bin/env python3
"""Deterministic seed generator for the Pellandry Software (DEMO) HubSpot test account.

All data is fictional: company domains end in .example.com, contact emails end in .example.com,
phones use the reserved 555-01xx range. Fixed seed -> identical output on every run.

Writes companies.json, contacts.json, deals.json and ground_truth.json next to this file.
ground_truth.json is for tests only and is never sent to HubSpot.
"""
import json
import random
import re
import sys
from pathlib import Path

SEED = 20261122
BATCH = "pdy-2026-11-22-a"  # value of the pdy_seed_batch property on every demo record
HERE = Path(__file__).resolve().parent

N_COMPANIES = 60
N_UNIQUE_PEOPLE = 170
N_DUP_A, N_DUP_B, N_DUP_C = 14, 10, 6  # 30 planted duplicate rows -> 200 contacts
N_ORPHANS = 15
N_DEALS = 25

STEMS = ["Brindlewood", "Cobaltine", "Dunmoor", "Elmcrest", "Fernhollow", "Glimmerton",
         "Harrowgate", "Ivyborne", "Juniperly", "Kestrelmoor", "Larkspire", "Mossbridge",
         "Nettlefold", "Oakenshaw", "Pinecrofter", "Quillbrook", "Ravenmere", "Saltmarsh",
         "Thistledown", "Umberfield"]
TAILS = ["Labs", "Systems", "Cloud", "Works", "Analytics", "Software"]

NICK = {"Jonathan": "Jon", "Elizabeth": "Liz", "Michael": "Mike", "Robert": "Rob",
        "William": "Will", "Katherine": "Kate", "Christopher": "Chris", "Alexander": "Alex",
        "Matthew": "Matt", "Daniel": "Dan", "Rebecca": "Becca", "Samuel": "Sam",
        "Nicholas": "Nick"}
NICK_FIRSTS = list(NICK)
OTHER_FIRSTS = ["Priya", "Wei", "Amara", "Diego", "Ines", "Tomas", "Hana", "Omar", "Leila",
                "Sven", "Mei", "Kwame", "Ananya", "Lucia", "Farid", "Greta", "Yusuf", "Noor",
                "Callum", "Marisol", "Dmitri", "Aisha", "Hiro", "Zainab", "Ravi"]
LASTS = ["Aldermere", "Bastion", "Calloway", "Dunleavy", "Eastwick", "Fairbourne", "Galloway",
         "Hartwell", "Ingram", "Jessop", "Kingsley", "Lockridge", "Marlowe", "Northcott",
         "Oakridge", "Penhallow", "Quinlan", "Rosethorn", "Stanhope", "Thackeray",
         "Underhill", "Vandermeer", "Whitcombe", "Yarrow", "Zeller", "Abara", "Bhatt",
         "Castellan", "Delgado", "Eze", "Fontaine", "Gupta", "Haddad", "Iyer", "Janssen",
         "Kowalczyk", "Lindqvist", "Moreau", "Nakamura", "Okafor"]

TITLES = {  # canonical -> messy variants
    "VP of Sales": ["Vice President, Sales", "VP Sales", "vp of sales"],
    "Head of RevOps": ["Head of Revenue Operations", "head of revops", "Revenue Ops Head"],
    "Director of Marketing": ["Marketing Director", "Dir. Marketing", "director marketing"],
    "Sales Operations Manager": ["Sales Ops Manager", "Manager, Sales Operations", "sales ops mgr"],
    "Chief Revenue Officer": ["CRO", "Chief Revenue Officer (CRO)", "chief revenue officer"],
    "Demand Generation Manager": ["Demand Gen Manager", "Manager, Demand Generation", "demand gen mgr"],
}
CANON_TITLES = list(TITLES)

COUNTRIES = [("United States", 0.70), ("Canada", 0.15), ("United Kingdom", 0.15)]
COUNTRY_VARIANTS = {
    "United States": ["USA", "U.S.", "United States of America", "us"],
    "Canada": ["CA", "Canada ", "canada"],
    "United Kingdom": ["UK", "U.K.", "Great Britain", "united kingdom"],
}
US_STATES = {"CA": ["Calif.", "California", "ca"], "TX": ["Tex.", "Texas", "tx"],
             "NY": ["N.Y.", "New York", "ny"], "WA": ["Wash.", "Washington", "wa"],
             "IL": ["Ill.", "Illinois", "il"], "MA": ["Mass.", "Massachusetts", "ma"],
             "CO": ["Colo.", "Colorado", "co"], "GA": ["Ga.", "Georgia", "ga"]}
AREA = {"CA": "415", "TX": "512", "NY": "212", "WA": "206", "IL": "312", "MA": "617",
        "CO": "303", "GA": "404"}
STAGES = ["appointmentscheduled", "qualifiedtobuy", "presentationscheduled",
          "decisionmakerboughtin", "contractsent", "closedwon", "closedlost"]
LIFECYCLE = ["subscriber", "lead", "marketingqualifiedlead", "salesqualifiedlead",
             "opportunity", "customer"]


def slug(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def phone_std(area, n):
    return f"+1 {area}-555-01{n:02d}"


def phone_variant(area, n, kind):
    return {0: f"({area}) 555-01{n:02d}", 1: f"{area}.555.01{n:02d}",
            2: f"{area}555​01{n:02d}".replace("​", ""), 3: f"+1 {area} 555 01{n:02d}"}[kind]


def pick_country(rng):
    r, acc = rng.random(), 0.0
    for name, w in COUNTRIES:
        acc += w
        if r <= acc:
            return name
    return COUNTRIES[0][0]


def build():
    rng = random.Random(SEED)

    # ---- companies
    names = [f"{s} {t}" for s in STEMS for t in TAILS]
    rng.shuffle(names)
    companies = []
    for i in range(N_COMPANIES):
        name = names[i]
        dom = slug(name) + ".example.com"
        country = pick_country(rng)
        state = rng.choice(list(US_STATES)) if country == "United States" else ""
        companies.append({"seed_id": f"co-{i+1:03d}", "properties": {
            "name": name, "domain": dom, "country": country, "state": state,
            "numberofemployees": str(rng.choice([25, 40, 80, 120, 200, 350, 600, 900])),
            "pdy_seed_batch": BATCH}})
    # company defects: nonstandard country (10), missing employees (8), missing country (6)
    idx = list(range(N_COMPANIES))
    rng.shuffle(idx)
    for i in idx[:10]:
        c = companies[i]["properties"]
        if c["country"] in COUNTRY_VARIANTS:
            c["country"] = rng.choice(COUNTRY_VARIANTS[c["country"]])
    for i in idx[10:18]:
        companies[i]["properties"]["numberofemployees"] = ""
    for i in idx[18:24]:
        companies[i]["properties"]["country"] = ""

    # ---- unique people
    firsts = NICK_FIRSTS * 4  # guarantees plenty of nickname-able first names (52)
    firsts = firsts[:40] + [rng.choice(OTHER_FIRSTS) for _ in range(N_UNIQUE_PEOPLE - 40)]
    rng.shuffle(firsts)
    people, used_emails = [], set()
    orphan_idx = set(rng.sample(range(N_UNIQUE_PEOPLE), N_ORPHANS))
    for i in range(N_UNIQUE_PEOPLE):
        first, last = firsts[i], rng.choice(LASTS)
        if i in orphan_idx:
            co, dom = None, "mailbox-demo.example.com"
        else:
            co = rng.randrange(N_COMPANIES)
            dom = companies[co]["properties"]["domain"]
        email = f"{slug(first)}.{slug(last)}@{dom}"
        n = 2
        while email in used_emails:
            email = f"{slug(first)}.{slug(last)}{n}@{dom}"
            n += 1
        used_emails.add(email)
        country = pick_country(rng)
        state = rng.choice(list(US_STATES)) if country == "United States" else ""
        area = AREA.get(state, "647" if country == "Canada" else "020")
        phone = phone_std(area if area != "020" else "415", rng.randrange(100))
        people.append({"co": co, "first": first, "last": last, "email": email,
                       "title": rng.choice(CANON_TITLES), "country": country,
                       "state": state, "phone": phone,
                       "lifecycle": rng.choice(LIFECYCLE)})

    # ---- planted duplicates (new rows, different email, so HubSpot accepts them)
    eligible = [i for i in range(N_UNIQUE_PEOPLE) if people[i]["co"] is not None]
    rng.shuffle(eligible)
    nick_elig = [i for i in eligible if people[i]["first"] in NICK]
    a_idx = [i for i in eligible if i not in nick_elig[:N_DUP_B]][:N_DUP_A]
    b_idx = nick_elig[:N_DUP_B]
    taken = set(a_idx) | set(b_idx)
    c_idx = [i for i in eligible if i not in taken and people[i]["phone"]][:N_DUP_C]
    dups, groups = [], []
    for kind, ids in (("A", a_idx), ("B", b_idx), ("C", c_idx)):
        for base in ids:
            p = people[base]
            d = dict(p)
            d["title"] = ""  # duplicates are thinner records
            dom = companies[p["co"]]["properties"]["domain"]
            if kind == "A":
                d["email"] = f"{slug(p['first'])[0]}{slug(p['last'])}@{dom}"
            elif kind == "B":
                d["first"] = NICK[p["first"]]
                d["email"] = f"{slug(d['first'])}.{slug(p['last'])}@{dom}"
            else:
                d["last"] = p["last"][:-1]  # one-letter typo
                d["email"] = f"{slug(p['first'])}.{slug(d['last'])}@{dom}"
            assert d["email"] not in used_emails
            used_emails.add(d["email"])
            d["dup_of"] = base
            d["dup_kind"] = kind
            dups.append(d)
            groups.append((kind, base))

    # ---- defects on people not involved in any duplicate group
    involved = set(a_idx) | set(b_idx) | set(c_idx)
    clean = [i for i in range(N_UNIQUE_PEOPLE) if i not in involved]
    rng.shuffle(clean)
    for i in clean[:25]:
        people[i]["title"] = ""
    for i in clean[25:33]:
        people[i]["last"] = ""
    for i in clean[33:53]:
        people[i]["country"] = ""
    for i in clean[53:113]:  # messy country
        c = people[i]["country"]
        if c in COUNTRY_VARIANTS:
            people[i]["country"] = rng.choice(COUNTRY_VARIANTS[c])
    for i in clean[113:153]:  # messy state, US only
        s = people[i]["state"]
        if s in US_STATES:
            people[i]["state"] = rng.choice(US_STATES[s])
    for i in clean[:100]:  # messy titles
        t = people[i]["title"]
        if t in TITLES and rng.random() < 0.5:
            people[i]["title"] = rng.choice(TITLES[t])
    for i in clean[100:140]:  # messy phones
        m = re.match(r"\+1 (\d{3})-555-01(\d{2})$", people[i]["phone"])
        if m:
            people[i]["phone"] = phone_variant(m.group(1), int(m.group(2)), rng.randrange(4))
    for i in clean[140:160]:
        people[i]["phone"] = ""

    contacts = []
    for n, p in enumerate(people + dups, start=1):
        contacts.append({"seed_id": f"ct-{n:03d}", "company_seed_id":
                         None if p["co"] is None else f"co-{p['co']+1:03d}",
                         "properties": {
                             "firstname": p["first"], "lastname": p["last"], "email": p["email"],
                             "jobtitle": p["title"], "phone": p["phone"],
                             "country": p["country"], "state": p["state"],
                             "lifecyclestage": p["lifecycle"], "pdy_seed_batch": BATCH}})

    # ---- deals on 25 distinct companies
    deal_cos = rng.sample(range(N_COMPANIES), N_DEALS)
    deals = []
    for n, ci in enumerate(deal_cos, start=1):
        stage = rng.choice(STAGES)
        deals.append({"seed_id": f"dl-{n:03d}", "company_seed_id": f"co-{ci+1:03d}",
                      "properties": {
                          "dealname": f"{companies[ci]['properties']['name']} - Platform subscription",
                          "pipeline": "default", "dealstage": stage,
                          "amount": str(rng.choice([12000, 24000, 36000, 60000, 90000, 150000])),
                          "closedate": "2027-0%d-15" % rng.randint(1, 6)}})
    for d in rng.sample(deals, 3):
        d["properties"]["amount"] = ""

    truth = {"seed": SEED, "batch": BATCH,
             "duplicate_pairs": [[f"ct-{b+1:03d}", f"ct-{N_UNIQUE_PEOPLE+k+1:03d}", kind]
                                 for k, (kind, b) in enumerate(groups)]}
    return companies, contacts, deals, truth


def main(outdir=HERE):
    companies, contacts, deals, truth = build()
    for name, data in (("companies", companies), ("contacts", contacts),
                       ("deals", deals), ("ground_truth", truth)):
        (Path(outdir) / f"{name}.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(f"companies={len(companies)} contacts={len(contacts)} deals={len(deals)} "
          f"planted_duplicate_rows={len(truth['duplicate_pairs'])}")


if __name__ == "__main__":
    main(*(sys.argv[1:2]))
