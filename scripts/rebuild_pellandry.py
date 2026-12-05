#!/usr/bin/env python3
"""Rebuild the Pellandry Software (DEMO) HubSpot test account from seed-data/.

Stages (run in order):
  seed   create custom properties, companies, contacts, deals and associations
  clean  standardize values and write dq_flags / dq_score
  merge  merge planted duplicate contacts into survivors (irreversible; needs --confirm-merge)
  check  read-only: verify the token and account ID, write nothing

Safety:
  - Token comes from HUBSPOT_PELLANDRY_TOKEN in ~/.optimate/secrets.env (HUBSPOT_TOKEN is accepted if set). It is never printed or logged.
  - The target account must equal HUBSPOT_PORTAL_ID, and must not be in
    HUBSPOT_FORBIDDEN_PORTAL_IDS. The account is verified against the API before EVERY write batch.
  - --dry-run makes no network calls.
  - Re-running `seed` is refused once out/id_map.json exists.
Standard library only.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dedupe  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed-data"
OUT = ROOT / "out"
BASE_URL = "https://api.hubapi.com"
CHUNK = 100

PROPS = {
    "contacts": ("contactinformation", [
        ("pdy_seed_batch", "Pellandry seed batch", "string", "text"),
        ("dq_flags", "DQ flags", "string", "text"),
        ("dq_score", "DQ score", "number", "number")]),
    "companies": ("companyinformation", [
        ("pdy_seed_batch", "Pellandry seed batch", "string", "text"),
        ("dq_flags", "DQ flags", "string", "text")]),
}


class Abort(Exception):
    pass


def load_env(path):
    """Master secrets file first, then the project .env. Variables already in the environment win; blank values are ignored."""
    master = Path(os.environ.get("OPTIMATE_SECRETS_FILE") or Path.home() / ".optimate" / "secrets.env")
    for p in (master, Path(path)):
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                v = v.strip().strip("'\"")
                if v:
                    os.environ.setdefault(k.strip(), v)


class Hub:
    def __init__(self, base_url, token, expected, forbidden, dry_run=False):
        self.base, self.token = base_url.rstrip("/"), token
        self.expected, self.forbidden, self.dry = str(expected or ""), set(forbidden), dry_run
        self.calls = 0

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        for attempt in range(5):
            req = urllib.request.Request(self.base + path, data=data, method=method)
            req.add_header("Authorization", "Bearer " + self.token)
            req.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    raw = r.read()
                    self.calls += 1
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503) and attempt < 4:
                    time.sleep(float(e.headers.get("Retry-After", 1 + attempt)))
                    continue
                detail = e.read().decode(errors="replace")[:300]
                raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {detail}") from None
        raise RuntimeError(f"{method} {path} failed after retries")

    def guard(self):
        """Verify the live account before every write batch."""
        if not self.expected:
            raise Abort("HUBSPOT_PORTAL_ID is not set")
        if self.expected in self.forbidden:
            raise Abort("target portal is on the forbidden list")
        try:
            info = self.call("GET", "/account-info/v3/details")
        except RuntimeError as e:
            raise Abort("could not verify the account (the key may lack the scope for "
                        "/account-info/v3/details); no write was attempted. " + str(e)[:160]) from None
        pid = str(info.get("portalId"))
        if pid != self.expected or pid in self.forbidden:
            raise Abort("token belongs to a different account than HUBSPOT_PORTAL_ID; stopping")

    def write(self, method, path, body):
        if self.dry:
            if body and "inputs" in body:
                shown = f"{len(body['inputs'])} inputs"
            else:
                shown = json.dumps(body) if body else "no body"
            print(f"[dry-run] {method} {path} ({shown})")
            return {"results": []}
        self.guard()
        return self.call(method, path, body)


def clean_props(props):
    return {k: v for k, v in props.items() if v not in ("", None)}


def chunks(seq, n=CHUNK):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def load_seed():
    return tuple(json.loads((SEED / f"{n}.json").read_text()) for n in ("companies", "contacts", "deals"))


def stage_seed(hub):
    if (OUT / "id_map.json").exists():
        raise Abort("out/id_map.json exists: already seeded. Remove it only if the account was rebuilt.")
    companies, contacts, deals = load_seed()
    for obj, (group, props) in PROPS.items():
        body = {"inputs": [{"name": n, "label": l, "type": t, "fieldType": f,
                            "groupName": group} for n, l, t, f in props]}
        try:
            hub.write("POST", f"/crm/v3/properties/{obj}/batch/create", body)
        except RuntimeError as e:
            if "409" not in str(e):
                raise
    ids = {"companies": {}, "contacts": {}, "deals": {}}
    for obj, rows, key in (("companies", companies, "domain"), ("contacts", contacts, "email"),
                           ("deals", deals, "dealname")):
        for part in chunks(rows):
            res = hub.write("POST", f"/crm/v3/objects/{obj}/batch/create",
                            {"inputs": [{"properties": clean_props(r["properties"])} for r in part]})
            by_key = {r["properties"].get(key): r["id"] for r in res.get("results", [])}
            for r in part:
                rid = by_key.get(r["properties"].get(key))
                if rid is not None:
                    ids[obj][r["seed_id"]] = rid
    for from_obj, to_obj, rows in (("contacts", "companies", contacts), ("deals", "companies", deals)):
        pairs = [(ids[from_obj].get(r["seed_id"]), ids["companies"].get(r.get("company_seed_id")))
                 for r in rows if r.get("company_seed_id")]
        pairs = [(a, b) for a, b in pairs if a and b]
        for part in chunks(pairs):
            hub.write("POST", f"/crm/v4/associations/{from_obj}/{to_obj}/batch/associate/default",
                      {"inputs": [{"from": {"id": a}, "to": {"id": b}} for a, b in part]})
    if not hub.dry:
        OUT.mkdir(exist_ok=True)
        (OUT / "id_map.json").write_text(json.dumps(ids, indent=1))
    print("seed:", {k: len(v) for k, v in ids.items()}, "api calls:", hub.calls)


def _ids():
    p = OUT / "id_map.json"
    if not p.exists():
        raise Abort("out/id_map.json missing: run the seed stage first")
    return json.loads(p.read_text())


def stage_clean(hub):
    companies, contacts, _ = load_seed()
    ids = _ids()
    dups = dedupe.duplicate_nonsurvivors(contacts)
    updates = []
    for i, c in enumerate(contacts):
        rid = ids["contacts"].get(c["seed_id"])
        if not rid:
            continue
        std = dedupe.standardize(c["properties"])
        is_dup = i in dups
        props = {k: std[k] for k in ("country", "state", "phone", "jobtitle") if std.get(k)}
        props["dq_flags"] = dedupe.dq_flags(std, is_dup)
        props["dq_score"] = str(dedupe.dq_score(std, is_dup))
        updates.append({"id": rid, "properties": props})
    for part in chunks(updates):
        hub.write("POST", "/crm/v3/objects/contacts/batch/update", {"inputs": part})
    cup = []
    for c in companies:
        rid = ids["companies"].get(c["seed_id"])
        if not rid:
            continue
        p = dict(c["properties"], country=dedupe.std_country(c["properties"].get("country")))
        flags = [f"missing:{f}" for f in ("country", "numberofemployees") if not p.get(f)]
        if p.get("country") and p["country"] not in dedupe.STD_COUNTRIES:
            flags.append("nonstandard:country")
        props = {"dq_flags": ";".join(flags)}
        if p.get("country"):
            props["country"] = p["country"]
        cup.append({"id": rid, "properties": props})
    for part in chunks(cup):
        hub.write("POST", "/crm/v3/objects/companies/batch/update", {"inputs": part})
    print("clean: contacts", len(updates), "companies", len(cup), "api calls:", hub.calls)


def stage_merge(hub, confirmed):
    if not confirmed:
        raise Abort("merge is irreversible: re-run with --confirm-merge")
    _, contacts, _ = load_seed()
    ids = _ids()
    pairs = []
    for group in dedupe.find_duplicate_groups(contacts):
        keep = dedupe.survivor(contacts, group)
        for i in group:
            if i == keep:
                continue
            a, b = ids["contacts"].get(contacts[keep]["seed_id"]), ids["contacts"].get(contacts[i]["seed_id"])
            if not (a and b):
                raise Abort(f"missing HubSpot ID for {contacts[keep]['seed_id']} or {contacts[i]['seed_id']}")
            pairs.append({"survivor": contacts[keep]["seed_id"], "survivor_id": a,
                          "merged": contacts[i]["seed_id"], "merged_id": b})
    plan_path = OUT / "merge_plan.json"
    if plan_path.exists():
        plan = json.loads(plan_path.read_text())
        key = lambda x: (str(x["survivor_id"]), str(x["merged_id"]))
        if sorted(map(key, plan)) != sorted(map(key, pairs)):
            raise Abort("out/merge_plan.json does not match the pairs computed from seed-data; stopping")
    log = []
    for pr in pairs:
        hub.write("POST", "/crm/v3/objects/contacts/merge",
                  {"primaryObjectId": str(pr["survivor_id"]), "objectIdToMerge": str(pr["merged_id"])})
        log.append(pr)
    if not hub.dry:
        (OUT / "merge_log.json").write_text(json.dumps(log, indent=1))
    print("merge:", len(log), "pairs", "api calls:", hub.calls)


def stage_check(hub):
    """Read-only: confirm the key works and belongs to the expected account. Writes nothing."""
    hub.guard()
    print("check: account verified; no write attempted")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["seed", "clean", "merge", "check"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--confirm-merge", action="store_true")
    ap.add_argument("--base-url", default=BASE_URL)
    ap.add_argument("--env-file", default=str(ROOT / ".env"))
    a = ap.parse_args(argv)
    load_env(a.env_file)
    token = os.environ.get("HUBSPOT_TOKEN") or os.environ.get("HUBSPOT_PELLANDRY_TOKEN", "")
    if not token and not a.dry_run:
        print("HUBSPOT_PELLANDRY_TOKEN missing (put it in ~/.optimate/secrets.env or .env)", file=sys.stderr)
        return 2
    forbidden = [x.strip() for x in os.environ.get("HUBSPOT_FORBIDDEN_PORTAL_IDS", "").split(",") if x.strip()]
    hub = Hub(a.base_url, token, os.environ.get("HUBSPOT_PORTAL_ID"), forbidden, a.dry_run)
    try:
        {"seed": stage_seed, "clean": stage_clean, "check": stage_check}.get(
            a.stage, lambda h: stage_merge(h, a.confirm_merge))(hub)
    except Abort as e:
        print("ABORT:", e, file=sys.stderr)
        return 3
    except RuntimeError as e:
        print("ERROR:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
