#!/usr/bin/env python3
"""Case 02 / 02-enrichment-waterfall: Apollo company enrichment (company-level fields only).

One endpoint, GET /api/v1/organizations/enrich?domain=..., 1 credit per company per Apollo's API pricing page
(rate is configurable because the real cost is confirmed from the response/credits page after the test call).
No people, contact, email or phone endpoints exist in this script, and only whitelisted company fields are kept.

Modes (nothing touches the network except test/run, and both need --yes-spend):
  plan  (default)  list the domains and projected credits; no key, no network
  test             enrich the FIRST not-yet-done domain only, record the response key names (no values), stop
  run              enrich the remaining domains; refuses to start until test succeeded

Safety:
  - hard cap on estimated credits (default and maximum 150), kept in a ledger so separate runs cannot exceed it
  - a credit is counted for every HTTP 200; the ledger is the conservative estimate, the Apollo credits page is the truth
  - stops on 401/403, on 5xx, and on 429 after 3 backoffs; never retries a 200
  - key from APOLLO_API_KEY (environment or ~/.optimate/secrets.env); never printed or written
  - outputs go only to out/02-enrichment-waterfall/, and only if .gitignore ignores out/
"""
import argparse, csv, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # repo root (cases/02-enrichment-waterfall/scripts/)
CASE_OUT = ROOT / "out" / "02-enrichment-waterfall"
DEFAULT_LIST = CASE_OUT / "candidates_locked_2026-11-22.csv"
ENDPOINT = "https://api.apollo.io/api/v1/organizations/enrich"  # the only URL this script may call
HARD_CAP = 150.0
# output column -> candidate Apollo organization keys (first present wins). Anything else is dropped.
WHITELIST = {
    "name": ["name"], "returned_domain": ["primary_domain"], "industry": ["industry"],
    "employee_count": ["estimated_num_employees"], "country": ["country"], "state": ["state"],
    "city": ["city"], "founded_year": ["founded_year"], "revenue_printed": ["annual_revenue_printed"],
    "linkedin_url": ["linkedin_url"],
}
COLUMNS = ["domain", "http_status", "matched", "domain_match"] + list(WHITELIST) + ["retrieved_at"]


def load_env_key(env_file=ROOT / ".env"):
    key = os.environ.get("APOLLO_API_KEY", "")
    master = Path(os.environ.get("OPTIMATE_SECRETS_FILE") or Path.home() / ".optimate" / "secrets.env")
    if not key and master.exists():  # the key lives only in the master file; the project .env is not read for it
        for line in master.read_text().splitlines():
            if line.startswith("APOLLO_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    return key


def load_domains(path):
    with open(path, newline="") as f:
        doms = [r["domain"].strip().lower() for r in csv.DictReader(f)]
    if len(set(doms)) != len(doms):
        raise SystemExit("duplicate domains in list")
    for d in doms:
        if d.startswith("www.") or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d):
            raise SystemExit(f"bad domain format: {d}")
    return doms


def http_transport(url, headers):
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        raise SystemExit(f"network error: {e.reason}")


def enrich_one(domain, key, header, transport, sleep=time.sleep, retries=3):
    url = ENDPOINT + "?" + urllib.parse.urlencode({"domain": domain})
    headers = {"accept": "application/json", header: key}
    status, body = 0, b""
    for attempt in range(retries + 1):
        status, body = transport(url, headers)
        if status != 429:
            break
        sleep(2 ** (attempt + 1))
    try:
        data = json.loads(body) if body else None
    except ValueError:
        data = None
    return status, data


def pick_org(data):
    org = data.get("organization") if isinstance(data, dict) else None
    return org if isinstance(org, dict) else None


def row_for(domain, status, org):
    row = {c: "" for c in COLUMNS}
    row.update(domain=domain, http_status=status, matched="Y" if org else "N",
               retrieved_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if org:
        for col, keys in WHITELIST.items():
            for k in keys:
                if org.get(k) not in (None, ""):
                    row[col] = org[k]
                    break
        row["domain_match"] = "Y" if str(row["returned_domain"]).lower() == domain else "N"
    return row


def read_results(outdir):
    p = outdir / "apollo_results.csv"
    if not p.exists():
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def append_row(outdir, row):
    p = outdir / "apollo_results.csv"
    new = not p.exists()
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)


def load_ledger(outdir):
    p = outdir / "apollo_ledger.json"
    return json.loads(p.read_text()) if p.exists() else {"spent_estimate": 0.0, "test_ok": False, "calls": 0}


def save_ledger(outdir, led):
    p = outdir / "apollo_ledger.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(led, indent=1))
    tmp.replace(p)


def write_schema_keys(outdir, data, org):
    # key names and value types only, never values: lets us confirm the response shape without storing vendor data
    desc = {"top_level": {k: type(v).__name__ for k, v in (data or {}).items()},
            "organization": {k: type(v).__name__ for k, v in (org or {}).items()}}
    (outdir / "apollo_schema_keys.json").write_text(json.dumps(desc, indent=1, sort_keys=True))


def run(mode, domains, outdir, key, header="x-api-key", transport=http_transport, rate=1.0,
        cap=HARD_CAP, pause=1.0, sleep=time.sleep, log=print):
    if cap > HARD_CAP:
        raise SystemExit(f"cap {cap} exceeds the case hard cap {HARD_CAP}")
    outdir.mkdir(parents=True, exist_ok=True)
    led = load_ledger(outdir)
    done = {r["domain"] for r in read_results(outdir)}
    todo = [d for d in domains if d not in done]
    projected = len(todo) * rate
    if mode == "plan":
        log(f"plan: {len(domains)} domains, {len(done)} done, {len(todo)} to do; projected {projected:g} credits; "
            f"spent so far (estimate) {led['spent_estimate']:g}; cap {cap:g}; test_ok={led['test_ok']}")
        return led
    if not key:
        raise SystemExit("APOLLO_API_KEY not found in the environment or ~/.optimate/secrets.env")
    if mode == "test":
        if led["test_ok"]:
            raise SystemExit("test already succeeded; use --mode run")
        todo = todo[:1]
    elif not led["test_ok"]:
        raise SystemExit("run refused: no successful test call recorded; run --mode test first")
    for d in todo:
        if led["spent_estimate"] + rate > cap:
            log(f"STOP: next call would pass the cap ({led['spent_estimate']:g} + {rate:g} > {cap:g})")
            break
        status, data = enrich_one(d, key, header, transport, sleep)
        if status in (401, 403):
            raise SystemExit(f"STOP: HTTP {status} (key or plan/scope problem). Nothing recorded for {d}.")
        if status == 429 or status >= 500:
            raise SystemExit(f"STOP: HTTP {status}. Nothing recorded for {d}.")
        org = pick_org(data) if status == 200 else None
        if status == 200:
            led["spent_estimate"] += rate
        led["calls"] += 1
        append_row(outdir, row_for(d, status, org))
        if mode == "test":
            write_schema_keys(outdir, data, org)
            led["test_ok"] = bool(status == 200 and org)
        save_ledger(outdir, led)
        log(f"{d}: HTTP {status}, matched={'Y' if org else 'N'}, est. credits {led['spent_estimate']:g}/{cap:g}")
        if mode == "test":
            log("test done. Read the real cost on the Apollo credits page, then rerun with --credits-per-call <real>.")
            break
        sleep(pause)
    return led


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["plan", "test", "run"], default="plan")
    ap.add_argument("--list", default=str(DEFAULT_LIST))
    ap.add_argument("--credits-per-call", type=float, default=1.0)
    ap.add_argument("--cap", type=float, default=HARD_CAP)
    ap.add_argument("--yes-spend", action="store_true", help="required for test and run")
    a = ap.parse_args(argv)
    gi = ROOT / ".gitignore"
    if not gi.exists() or "out/" not in gi.read_text().split():
        raise SystemExit("refusing: .gitignore must ignore out/ before real company data is written")
    if a.mode != "plan" and not a.yes_spend:
        raise SystemExit("test/run spend Apollo credits: pass --yes-spend after David's OK")
    header = os.environ.get("APOLLO_AUTH_HEADER", "x-api-key")  # [unverified] header name; test call confirms
    key = "" if a.mode == "plan" else load_env_key()
    run(a.mode, load_domains(a.list), CASE_OUT, key, header=header, rate=a.credits_per_call, cap=a.cap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
