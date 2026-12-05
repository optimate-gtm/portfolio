#!/usr/bin/env python3
"""
Step 0: Full portal backup (READ-ONLY).

Pulls a portal-wide snapshot of a HubSpot account into backups/<account>_<UTC timestamp>/ as JSON + CSV.
Never writes to HubSpot. Enforced in code, not by convention:
  - GET is always allowed.
  - POST is allowed ONLY for an allowlist of read endpoints (association batch read, list search,
    workflow batch read). Any other write verb or path raises ReadOnlyViolation before a request is sent.

Credential: HUBSPOT_SERVICE_KEY, or HUBSPOT_TOKEN (taken from HUBSPOT_PELLANDRY_TOKEN in ~/.optimate/secrets.env). Settings such as portal IDs stay in the gitignored .env.
It is never printed, logged or written to the backup.

Portal guard (fail closed): HUBSPOT_PORTAL_ID must be set in .env, must not be listed in
HUBSPOT_FORBIDDEN_PORTAL_IDS, and the key must verify (account-info) as belonging to that same
portal. If any of these fails, nothing is read or written. --expect-portal is an optional extra check.
Run it yourself from Terminal:

    python3 scripts/step0_export.py --env-file .env
    python3 scripts/step0_export.py --dry-run          # lists what it would call, makes no requests

Needs, at minimum, read scopes for: crm.objects.{contacts,companies,deals,tickets}.read,
crm.schemas.*.read, crm.objects.owners.read, automation, forms, crm.lists.read, settings.users.read.
Anything the key cannot read is recorded in manifest.json under "skipped" (not an error), so a
Professional-tier or scope gap never aborts the run.
"""
import argparse, csv, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://api.hubapi.com"
STANDARD_OBJECTS = ["contacts", "companies", "deals", "tickets"]
MAX_URL_PROPS_CHARS = 5500       # keep GET urls well under common 8k limits
ASSOC_BATCH = 1000               # v4 associations batch read max ids per request
PAGE = 100                       # list endpoint page size for objects with properties

READ_POST_ALLOWLIST = [
    re.compile(r"^/crm/(v4/)?associations/[^/]+/[^/]+/batch/read$"),
    re.compile(r"^/crm/v3/lists/search$"),
    re.compile(r"^/automation/v4/flows/batch/read$"),
]


class ReadOnlyViolation(Exception):
    pass


class Skipped(Exception):
    def __init__(self, status, why): self.status, self.why = status, why


def load_env(path):
    """Master secrets file first, then the project .env. Variables already in the environment win; blank values are ignored."""
    master = Path(os.environ.get("OPTIMATE_SECRETS_FILE") or Path.home() / ".optimate" / "secrets.env")
    for p in (master, Path(path)):
        if p.exists():
            for line in p.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().strip("'\"")
                    if v:
                        os.environ.setdefault(k.strip(), v)
    # Keys live only in the master file. HUBSPOT_TOKEN is the master's HUBSPOT_PELLANDRY_TOKEN unless a shell export or
    # an explicit profile file already set it (the audit profiles use their own key and portal).
    if not os.environ.get("HUBSPOT_TOKEN") and os.environ.get("HUBSPOT_PELLANDRY_TOKEN"):
        os.environ["HUBSPOT_TOKEN"] = os.environ["HUBSPOT_PELLANDRY_TOKEN"]


def parse_id_list(raw):
    return [x.strip() for x in (raw or "").split(",") if x.strip()]


def check_portal_config(portal_id, forbidden):
    """Refuse before any request when the target portal is unset or forbidden."""
    pid = str(portal_id or "").strip()
    if not pid:
        raise SystemExit("STOP: HUBSPOT_PORTAL_ID is not set in .env. Nothing exported.")
    if pid in {str(x).strip() for x in (forbidden or ())}:
        raise SystemExit("STOP: HUBSPOT_PORTAL_ID is on HUBSPOT_FORBIDDEN_PORTAL_IDS. Nothing exported.")
    return pid


def assert_read_only(method, path):
    m = method.upper()
    if m == "GET":
        return
    if m == "POST" and any(r.match(path) for r in READ_POST_ALLOWLIST):
        return
    raise ReadOnlyViolation(f"{m} {path} is not on the read-only allowlist")


def urllib_transport(token):
    def send(method, url, body):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {}), dict(r.headers)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try: payload = json.loads(raw) if raw else {}
            except Exception: payload = {"raw": raw[:300].decode("utf-8", "replace")}
            return e.code, payload, dict(e.headers or {})
    return send


class Client:
    def __init__(self, transport, sleep=0.12, max_retries=5, base=BASE):
        self.t, self.sleep, self.max_retries, self.base = transport, sleep, max_retries, base
        self.calls = 0

    def request(self, method, path, params=None, body=None):
        assert_read_only(method, path)
        url = self.base + path + (("?" + urllib.parse.urlencode(params, doseq=True)) if params else "")
        for attempt in range(self.max_retries):
            self.calls += 1
            status, payload, headers = self.t(method, url, body)
            if status == 429 or status >= 500:
                wait = float(headers.get("Retry-After", 0) or 0) or min(2 ** attempt, 20)
                time.sleep(wait); continue
            time.sleep(self.sleep)
            if status in (401, 403, 404):
                msg = payload.get("message", "") if isinstance(payload, dict) else ""
                raise Skipped(status, msg[:200] or f"HTTP {status}")
            if status >= 400:
                raise RuntimeError(f"HTTP {status} on {method} {path}: {str(payload)[:200]}")
            return payload
        raise RuntimeError(f"gave up after {self.max_retries} attempts: {method} {path}")

    def get(self, path, params=None): return self.request("GET", path, params)
    def post(self, path, body, params=None): return self.request("POST", path, params, body)

    def paged(self, path, params=None, results_key="results"):
        params, out, after = dict(params or {}), [], None
        while True:
            if after: params["after"] = after
            d = self.get(path, params)
            out.extend(d.get(results_key, []))
            after = (d.get("paging") or {}).get("next", {}).get("after")
            if not after: return out


def chunk(seq, n):
    for i in range(0, len(seq), n): yield seq[i:i + n]


def prop_chunks(names, base_len=200):
    cur, size = [], base_len
    for n in names:
        if cur and size + len(n) + 1 > MAX_URL_PROPS_CHARS:
            yield cur; cur, size = [], base_len
        cur.append(n); size += len(n) + 1
    if cur: yield cur


def export_objects(c, obj, prop_names):
    """All records (non-archived) with ALL properties. Uses the list endpoint (no 10k cap), property names chunked."""
    merged = {}
    for names in prop_chunks(prop_names):
        after = None
        while True:
            params = {"limit": PAGE, "properties": ",".join(names), "archived": "false"}
            if after: params["after"] = after
            d = c.get(f"/crm/v3/objects/{obj}", params)
            for r in d.get("results", []):
                m = merged.setdefault(r["id"], {"id": r["id"], "properties": {}, "createdAt": r.get("createdAt"), "updatedAt": r.get("updatedAt")})
                m["properties"].update(r.get("properties") or {})
            after = (d.get("paging") or {}).get("next", {}).get("after")
            if not after: break
    return list(merged.values())


def export_associations(c, from_obj, to_obj, ids):
    out = []
    for batch in chunk(ids, ASSOC_BATCH):
        d = c.post(f"/crm/v4/associations/{from_obj}/{to_obj}/batch/read", {"inputs": [{"id": i} for i in batch]})
        for res in d.get("results", []):
            fr = res.get("from", {}).get("id")
            for to in res.get("to", []):
                labels = [(t.get("label") or t.get("typeId")) for t in to.get("associationTypes", [])]
                out.append({"from_object": from_obj, "from_id": fr, "to_object": to_obj,
                            "to_id": str(to.get("toObjectId")), "types": labels})
    return out


def flatten(v):
    if isinstance(v, (dict, list)): return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return "" if v is None else v


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True))


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or sorted({k for r in rows for k in r})
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows: w.writerow({k: flatten(r.get(k)) for k in fields})


def run(c, outdir, objects, expect_portal=None, include_archived_owners=True, log=print, portal_id=None, forbidden=()):
    portal_id = check_portal_config(portal_id, forbidden)
    forbidden = {str(x).strip() for x in (forbidden or ())}
    manifest = {"started": datetime.now(timezone.utc).isoformat(), "read_only": True, "sections": {}, "skipped": {}, "manual_checks": MANUAL_CHECKS}

    def section(name, fn):
        try:
            n = fn()
            manifest["sections"][name] = n
            log(f"  ok   {name}: {n}")
        except Skipped as s:
            manifest["skipped"][name] = {"status": s.status, "why": s.why}
            log(f"  skip {name}: HTTP {s.status} {s.why}")

    # account identity: the key must belong to HUBSPOT_PORTAL_ID, and the portal must not be forbidden
    try:
        det = c.get("/account-info/v3/details")
    except Skipped as s:
        raise SystemExit("STOP: cannot verify the portal id (account-info not readable). Nothing exported.")
    live = str(det.get("portalId"))
    if live != portal_id or live in forbidden:
        raise SystemExit(f"STOP: key belongs to portal {live}, expected {portal_id} (HUBSPOT_PORTAL_ID). Nothing exported.")
    if expect_portal and live != str(expect_portal):
        raise SystemExit(f"STOP: key belongs to portal {live}, expected {expect_portal}. Nothing exported.")
    manifest["account"] = {"portalId": det.get("portalId"), "accountType": det.get("accountType"),
                           "timeZone": det.get("timeZone"), "currency": det.get("companyCurrency")}

    # schema first: property definitions drive the record pulls
    props = {}
    def do_props():
        total = 0
        for o in objects:
            d = c.get(f"/crm/v3/properties/{o}", {"archived": "false"}).get("results", [])
            props[o] = d; total += len(d)
            write_json(outdir / "json" / f"properties_{o}.json", d)
            write_csv(outdir / "csv" / f"properties_{o}.csv",
                      [{**{k: p.get(k) for k in ("name", "label", "type", "fieldType", "groupName", "hubspotDefined", "calculated", "hasUniqueValue", "formField", "createdUserId", "createdAt", "updatedAt", "description")},
                        "option_count": len(p.get("options") or []), "options": [o2.get("label") + "=" + str(o2.get("value")) for o2 in (p.get("options") or [])]} for p in d])
            try:
                g = c.get(f"/crm/v3/properties/{o}/groups").get("results", [])
                write_json(outdir / "json" / f"property_groups_{o}.json", g)
            except Skipped: pass
        return total
    section("properties", do_props)

    counts = {}
    def do_objects():
        for o in objects:
            names = [p["name"] for p in props.get(o, [])] or ["email", "name", "domain"]
            recs = export_objects(c, o, names)
            counts[o] = len(recs)
            write_json(outdir / "json" / f"{o}.json", recs)
            write_csv(outdir / "csv" / f"{o}.csv", [{"id": r["id"], "createdAt": r["createdAt"], "updatedAt": r["updatedAt"], **r["properties"]} for r in recs],
                      ["id", "createdAt", "updatedAt"] + names)
        return counts
    section("objects", do_objects)

    def do_assoc():
        pairs = [(a, b) for a in objects for b in objects if a != b and (a, b) in {("contacts", "companies"), ("companies", "contacts"), ("deals", "contacts"), ("deals", "companies"), ("tickets", "contacts"), ("tickets", "companies"), ("contacts", "deals"), ("companies", "deals")}]
        allrows = []
        for a, b in pairs:
            ids = [r["id"] for r in json.loads((outdir / "json" / f"{a}.json").read_text())] if (outdir / "json" / f"{a}.json").exists() else []
            if ids: allrows.extend(export_associations(c, a, b, ids))
        write_json(outdir / "json" / "associations.json", allrows)
        write_csv(outdir / "csv" / "associations.csv", allrows, ["from_object", "from_id", "to_object", "to_id", "types"])
        return len(allrows)
    section("associations", do_assoc)

    def do_pipelines():
        n = 0
        for o in [x for x in objects if x in ("deals", "tickets")]:
            d = c.get(f"/crm/v3/pipelines/{o}").get("results", [])
            write_json(outdir / "json" / f"pipelines_{o}.json", d); n += len(d)
            write_csv(outdir / "csv" / f"pipelines_{o}.csv", [{"pipeline_id": p["id"], "pipeline": p.get("label"), "stage_id": s["id"], "stage": s.get("label"), "order": s.get("displayOrder"), "metadata": s.get("metadata")} for p in d for s in p.get("stages", [])])
        return n
    section("pipelines", do_pipelines)

    def do_owners():
        rows = c.paged("/crm/v3/owners", {"limit": 100, "archived": "false"})
        if include_archived_owners:
            rows += c.paged("/crm/v3/owners", {"limit": 100, "archived": "true"})
        write_json(outdir / "json" / "owners.json", rows)
        write_csv(outdir / "csv" / "owners.csv", rows, ["id", "userId", "email", "firstName", "lastName", "archived", "teams"])
        return len(rows)
    section("owners", do_owners)

    def do_teams():
        d = c.get("/settings/v3/users/teams").get("results", [])
        write_json(outdir / "json" / "teams.json", d)
        return len(d)
    section("teams", do_teams)

    def do_users():
        d = c.paged("/settings/v3/users", {"limit": 100})
        write_json(outdir / "json" / "users.json", d)
        write_csv(outdir / "csv" / "users.csv", d, ["id", "email", "roleIds", "primaryTeamId", "superAdmin"])
        return len(d)
    section("users", do_users)

    def do_workflows():
        flows = c.paged("/automation/v4/flows", {"limit": 100})
        full = []
        for batch in chunk([f["id"] for f in flows], 50):
            try:
                d = c.post("/automation/v4/flows/batch/read", {"inputs": [{"flowId": i, "type": "FLOW_ID"} for i in batch]})
                full.extend(d.get("results", []))
            except (Skipped, RuntimeError):
                for i in batch: full.append(c.get(f"/automation/v4/flows/{i}"))
        write_json(outdir / "json" / "workflows.json", full)
        write_csv(outdir / "csv" / "workflows.csv", [{"id": f.get("id"), "name": f.get("name"), "type": f.get("type"), "objectTypeId": f.get("objectTypeId"), "isEnabled": f.get("isEnabled"),
                                                      "action_count": len(f.get("actions") or []), "updatedAt": f.get("updatedAt"), "createdAt": f.get("createdAt")} for f in full])
        return len(full)
    section("workflows", do_workflows)

    def do_forms():
        rows = c.paged("/marketing/v3/forms", {"limit": 100})
        write_json(outdir / "json" / "forms.json", rows)
        write_csv(outdir / "csv" / "forms.csv", [{"id": f.get("id"), "name": f.get("name"), "formType": f.get("formType"), "archived": f.get("archived"), "updatedAt": f.get("updatedAt")} for f in rows])
        return len(rows)
    section("forms", do_forms)

    def do_lists():
        lists, offset = [], 0
        while True:
            d = c.post("/crm/v3/lists/search", {"query": "", "count": 500, "offset": offset})
            lists.extend(d.get("lists", []))
            if not d.get("hasMore"): break
            offset = d.get("offset", offset + 500)
        write_json(outdir / "json" / "lists.json", lists)
        write_csv(outdir / "csv" / "lists.csv", lists, ["listId", "name", "objectTypeId", "processingType", "size", "createdAt", "updatedAt", "filtersUpdatedAt"])
        return len(lists)
    section("lists", do_lists)

    def do_limits():
        out = {}
        for k in ("records", "associations", "custom-properties", "pipelines"):
            try: out[k] = c.get(f"/crm/v3/limits/{k}")
            except Skipped: pass
        if not out: raise Skipped(404, "limits endpoints not readable with this key")
        write_json(outdir / "json" / "limits.json", out)
        return len(out)
    section("limits", do_limits)

    def do_audit():
        d = c.get("/account-info/v3/activity/audit-logs", {"limit": 200}).get("results", [])
        write_json(outdir / "json" / "audit_logs.json", d)
        return len(d)
    section("audit-logs (Enterprise only)", do_audit)

    manifest["finished"] = datetime.now(timezone.utc).isoformat()
    manifest["api_calls"] = c.calls
    write_json(outdir / "manifest.json", manifest)
    return manifest


MANUAL_CHECKS = [
    "Connected apps inventory (Settings > Integrations > Connected apps): no public API lists installed apps. Screenshot or export by hand.",
    "Which workflows, lists, reports or forms USE a given property: no API for property usage. Use Property > 'Used in' panel, or infer from the workflow/form/list definitions in this export.",
    "Saved reports and dashboards: not exportable through the CRM API. Export from the Reports tool or screenshot; record owner and last-viewed.",
    "Sequences, snippets, templates, playbooks, call scripts: check by hand (Sales Hub tools).",
    "Marketing emails, landing pages, CTAs, file manager inventory: separate APIs and scopes; out of scope for Step 0 v0.1.",
    "Salesforce / Apollo / other sync settings (direction, field mappings, delete-sync, inclusion list): read in the integration's own settings page; not in the CRM API.",
    "Property change history (who or what wrote a value): per-record API with history; sample records by hand, do not bulk pull in Step 0.",
    "Audit log, login history, security activity: Enterprise only; if skipped here, take a Security Center screenshot (super admins, 2FA, inactive users).",
    "Permission sets and field-level permissions: Enterprise UI; no export.",
    "Merge history: export from Manage duplicates > Merge history in the UI (the pre-merge gate requires it).",
    "Tracking code, domain connections, cookie banner, spam-protection settings: UI only.",
    "Data Quality Command Center findings and Data Health scores: UI only, screenshot.",
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", default=str(ROOT / ".env"))
    ap.add_argument("--out-root", default=str(ROOT / "backups"))
    ap.add_argument("--expect-portal", help="optional extra check: refuse unless the key's portal id also equals this")
    ap.add_argument("--objects", default=",".join(STANDARD_OBJECTS))
    ap.add_argument("--base-url", default=BASE)
    ap.add_argument("--dry-run", action="store_true", help="print the plan; make no requests")
    a = ap.parse_args()
    objects = [o.strip() for o in a.objects.split(",") if o.strip()]
    if a.dry_run:
        print("DRY RUN (no requests). Would read:\n  properties+groups, records (all properties), associations, pipelines, owners, teams, users, workflows, forms, lists, limits, audit-logs")
        print("objects:", objects, "| read-only POST allowlist:", [r.pattern for r in READ_POST_ALLOWLIST])
        return 0
    load_env(a.env_file)
    token = os.environ.get("HUBSPOT_SERVICE_KEY") or os.environ.get("HUBSPOT_TOKEN") or os.environ.get("HUBSPOT_PELLANDRY_TOKEN")
    if not token:
        print("No HUBSPOT_SERVICE_KEY, HUBSPOT_TOKEN or HUBSPOT_PELLANDRY_TOKEN in the environment, ~/.optimate/secrets.env or .env", file=sys.stderr); return 2
    portal_id = os.environ.get("HUBSPOT_PORTAL_ID")
    forbidden = parse_id_list(os.environ.get("HUBSPOT_FORBIDDEN_PORTAL_IDS"))
    check_portal_config(portal_id, forbidden)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    outdir = Path(a.out_root) / f"export_{ts}"
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"Step 0 export (read-only) -> {outdir}")
    c = Client(urllib_transport(token), base=a.base_url)
    m = run(c, outdir, objects, a.expect_portal, portal_id=portal_id, forbidden=forbidden)
    print(f"done: {len(m['sections'])} sections, {len(m['skipped'])} skipped, {m['api_calls']} calls. See manifest.json for gaps and manual checks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
