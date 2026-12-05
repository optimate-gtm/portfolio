#!/usr/bin/env python3
"""
Step 0 analysis: reads a backups/export_<ts>/ folder (produced by step0_export.py) and writes
findings.json, findings.csv and summary.md next to it. Offline and read-only: no network, no HubSpot calls.

Checks (each finding has: module, check, severity, object, item, detail, evidence):
  schema      fill rates, unused properties, overlapping/near-duplicate properties, picklist drift
  automation  properties written by more than one workflow, trigger/write loops, disabled-but-referenced, workflow count
  capture     form field -> property mapping conflicts, forms mapping to missing properties
  data        duplicate emails/domains/names, missing key fields, orphan records, stale deals, missing lifecycle
  governance  owners: records assigned to archived owners; super admin count
Thresholds are parameters, not claims about what is "healthy"; they are labeled [Assumption] in the report.
"""
import argparse, csv, json, re, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

FREEMAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "aol.com", "proton.me", "protonmail.com", "live.com", "msn.com"}
LEGAL_SUFFIX = re.compile(r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|company|gmbh|plc|sa|bv|llp|lp)\b\.?", re.I)
SYSTEM_PREFIXES = ("hs_", "hubspot_", "hs-")


def load(d, name, default=None):
    p = Path(d) / "json" / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else (default if default is not None else [])


def norm_label(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def norm_company(s):
    s = LEGAL_SUFFIX.sub("", (s or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def reg_domain(s):
    s = (s or "").lower().strip()
    s = re.sub(r"^https?://", "", s).split("/")[0]
    s = re.sub(r"^www\.", "", s)
    return s


def F(module, check, severity, obj, item, detail, evidence=None):
    return {"module": module, "check": check, "severity": severity, "object": obj, "item": item, "detail": detail, "evidence": evidence or {}}


# ---------- schema ----------
def schema_checks(d, p):
    out, fill = [], []
    for obj in p["objects"]:
        props = load(d, f"properties_{obj}")
        recs = load(d, obj)
        n = len(recs)
        for pr in props:
            name = pr["name"]
            if n:
                filled = sum(1 for r in recs if (r["properties"].get(name) not in (None, "")))
            else:
                filled = 0
            rate = filled / n if n else None
            custom = not pr.get("hubspotDefined", False)
            fill.append({"object": obj, "property": name, "label": pr.get("label"), "type": pr.get("type"), "custom": custom, "filled": filled, "records": n, "fill_rate": None if rate is None else round(rate, 4)})
            if custom and n >= p["min_records"] and filled == 0 and not pr.get("calculated"):
                out.append(F("schema", "unused-property", "medium", obj, name, f"Custom property '{pr.get('label')}' has no values on {n} records", {"records": n}))
            elif custom and n >= p["min_records"] and rate is not None and rate < p["low_fill"]:
                out.append(F("schema", "low-fill-property", "low", obj, name, f"Custom property filled on {rate:.1%} of {n} records [threshold is an Assumption: {p['low_fill']:.0%}]", {"filled": filled, "records": n}))
        # overlap: same normalized label, or labels sharing all tokens, among custom + standard
        by_label = defaultdict(list)
        for pr in props:
            if pr.get("hidden"): continue
            by_label[norm_label(pr.get("label"))].append(pr["name"])
        for lab, names in by_label.items():
            if lab and len(names) > 1:
                out.append(F("schema", "duplicate-label", "medium", obj, ", ".join(sorted(names)), f"{len(names)} properties share the label '{lab}'", {"names": names}))
        toks = {pr["name"]: frozenset(norm_label(pr.get("label")).split()) for pr in props if not pr.get("hidden") and pr["name"].startswith(SYSTEM_PREFIXES) is False}
        seen = set()
        items = [(k, v) for k, v in toks.items() if v]
        for i, (a, ta) in enumerate(items):
            for b, tb in items[i + 1:]:
                if ta == tb:
                    continue          # identical labels are reported by duplicate-label
                if len(ta) > 1 and len(tb) > 1 and (ta < tb or tb < ta):
                    key = tuple(sorted((a, b)))
                    if key in seen: continue
                    seen.add(key)
                    out.append(F("schema", "overlapping-properties", "low", obj, f"{a} / {b}", "Labels overlap (one is a token subset of the other); check whether both are needed", {"a": a, "b": b}))
        # picklist drift
        for pr in props:
            opts = pr.get("options") or []
            if pr.get("type") != "enumeration" or not opts: continue
            labs = defaultdict(list)
            for o in opts: labs[norm_label(o.get("label"))].append(o.get("label"))
            for k, v in labs.items():
                if len(v) > 1:
                    out.append(F("schema", "picklist-near-duplicate-options", "medium", obj, pr["name"], f"Options differ only by case/punctuation: {v}", {"options": v}))
            allowed = {o.get("value") for o in opts}
            if recs:
                vals = Counter()
                for r in recs:
                    v = r["properties"].get(pr["name"])
                    if v not in (None, ""):
                        for x in str(v).split(";"): vals[x] += 1
                bad = {k: c for k, c in vals.items() if k not in allowed}
                if bad:
                    out.append(F("schema", "picklist-values-not-in-options", "high", obj, pr["name"], f"{sum(bad.values())} record values are not among the defined options", {"values": dict(list(bad.items())[:20])}))
    return out, fill


# ---------- automation ----------
def walk(o, key):
    """yield all values for dict key anywhere in nested structure"""
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key: yield v
            yield from walk(v, key)
    elif isinstance(o, list):
        for x in o: yield from walk(x, key)


def wf_writes(flow):
    w = []
    for a in flow.get("actions") or []:
        f = a.get("fields") or {}
        pn = f.get("property_name") or f.get("propertyName")
        if pn: w.append({"property": pn, "action_type": a.get("actionTypeId"), "action_id": a.get("actionId"), "target_assoc": bool(f.get("association"))})
        for prop in (f.get("properties") or []) if isinstance(f.get("properties"), list) else []:
            nm = prop.get("targetProperty") or prop.get("property_name") or prop.get("name") if isinstance(prop, dict) else None
            if nm: w.append({"property": nm, "action_type": a.get("actionTypeId"), "action_id": a.get("actionId"), "target_assoc": False})
    return w


def wf_triggers(flow):
    props = set()
    ec = flow.get("enrollmentCriteria") or {}
    for v in walk(ec, "property"):
        if isinstance(v, str): props.add(v)
    for v in walk(ec, "propertyName"):
        if isinstance(v, str): props.add(v)
    return props


def automation_checks(d, p):
    out = []
    flows = load(d, "workflows")
    if not flows: return out, {}
    n_enabled = sum(1 for f in flows if f.get("isEnabled"))
    out.append(F("automation", "workflow-inventory", "info", "workflows", "all", f"{len(flows)} workflows, {n_enabled} enabled, {len(flows) - n_enabled} off", {"total": len(flows), "enabled": n_enabled}))
    writers = defaultdict(list)
    triggers = {}
    for f in flows:
        obj = f.get("objectTypeId")
        for w in wf_writes(f):
            if w["target_assoc"]: continue
            writers[(obj, w["property"])].append({"flow": f.get("name"), "id": f.get("id"), "enabled": bool(f.get("isEnabled"))})
        triggers[f.get("id")] = (f.get("name"), obj, wf_triggers(f), bool(f.get("isEnabled")))
    for (obj, prop), ws in sorted(writers.items(), key=lambda kv: str(kv[0])):
        live = {w["id"] for w in ws if w["enabled"]}
        if len(live) > 1:
            out.append(F("automation", "multiple-writers", "high", obj, prop, f"{len(live)} enabled workflows write '{prop}'", {"workflows": [w["flow"] for w in ws if w["enabled"]]}))
        elif len(ws) > len(live) and live:
            out.append(F("automation", "writer-also-in-disabled-workflows", "low", obj, prop, "Property is also written by disabled workflows (dependency map before cleanup)", {"workflows": [w["flow"] for w in ws]}))
    # self-trigger loop and cross-trigger loop (a writes X, b triggers on X, b writes Y, a triggers on Y)
    for fid, (name, obj, trig, en) in triggers.items():
        if not en: continue
        f = next(x for x in flows if x.get("id") == fid)
        mine = {w["property"] for w in wf_writes(f) if not w["target_assoc"]}
        if mine & trig:
            out.append(F("automation", "self-trigger-risk", "medium", obj, name, f"Workflow writes a property it is triggered by: {sorted(mine & trig)}; check re-enrollment setting", {"properties": sorted(mine & trig)}))
    ids = [i for i, t in triggers.items() if t[3]]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            fa = next(x for x in flows if x.get("id") == a); fb = next(x for x in flows if x.get("id") == b)
            wa = {w["property"] for w in wf_writes(fa) if not w["target_assoc"]}; wb = {w["property"] for w in wf_writes(fb) if not w["target_assoc"]}
            if wa & triggers[b][2] and wb & triggers[a][2]:
                out.append(F("automation", "cross-trigger-loop-risk", "high", triggers[a][1], f"{triggers[a][0]} <-> {triggers[b][0]}", "Each workflow writes a property the other is triggered by", {"a_writes": sorted(wa & triggers[b][2]), "b_writes": sorted(wb & triggers[a][2])}))
    if len(flows) > p["workflow_review"]:
        out.append(F("automation", "workflow-count", "low", "workflows", "all", f"{len(flows)} workflows exceeds the review threshold {p['workflow_review']} [Assumption: practitioner rule of thumb, not a HubSpot limit]", {}))
    return out, {f"{o}:{pr}": ws for (o, pr), ws in writers.items()}


# ---------- capture ----------
def capture_checks(d, p, writers):
    out = []
    forms = load(d, "forms")
    if not forms: return out
    pnames = {o: {x["name"] for x in load(d, f"properties_{o}")} for o in p["objects"]}
    allnames = set().union(*pnames.values()) if pnames else set()
    label_map = defaultdict(set)   # field label -> properties used across forms
    live = [f for f in forms if not f.get("archived")]
    out.append(F("capture", "form-inventory", "info", "forms", "all", f"{len(live)} live forms, {len(forms) - len(live)} archived", {}))
    for f in live:
        for grp in f.get("fieldGroups") or []:
            for fld in grp.get("fields") or []:
                nm = fld.get("name")
                label_map[norm_label(fld.get("label"))].add(nm)
                if nm and nm not in allnames:
                    out.append(F("capture", "form-field-unmapped-property", "high", "forms", f.get("name"), f"Field '{fld.get('label')}' maps to '{nm}', which is not a defined property", {"field": nm}))
    for lab, ps in label_map.items():
        if lab and len(ps) > 1:
            out.append(F("capture", "same-label-different-properties", "medium", "forms", lab, f"Forms collect '{lab}' into different properties: {sorted(ps)}", {"properties": sorted(ps)}))
    # forms writing to properties that workflows also write (field fight)
    formprops = {fld.get("name") for f in live for g in f.get("fieldGroups") or [] for fld in g.get("fields") or []}
    for key, ws in writers.items():
        o, pr = key.split(":", 1)
        if pr in formprops and any(w["enabled"] for w in ws):
            out.append(F("capture", "form-and-workflow-write-same-property", "medium", o, pr, "A form field and an enabled workflow both write this property", {"workflows": [w["flow"] for w in ws]}))
    return out


# ---------- data / identity / associations ----------
def parse_ts(s):
    if not s: return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        try: return datetime.fromtimestamp(int(s) / 1000, tz=timezone.utc)
        except Exception: return None


def data_checks(d, p):
    out = []
    contacts, companies, deals = load(d, "contacts"), load(d, "companies"), load(d, "deals")
    assoc = load(d, "associations")
    c2co = defaultdict(set); co2c = defaultdict(set); d2co = defaultdict(set); d2c = defaultdict(set)
    for a in assoc:
        if a["from_object"] == "contacts" and a["to_object"] == "companies": c2co[a["from_id"]].add(a["to_id"])
        if a["from_object"] == "companies" and a["to_object"] == "contacts": co2c[a["from_id"]].add(a["to_id"])
        if a["from_object"] == "deals" and a["to_object"] == "companies": d2co[a["from_id"]].add(a["to_id"])
        if a["from_object"] == "deals" and a["to_object"] == "contacts": d2c[a["from_id"]].add(a["to_id"])
    # duplicate emails
    em = defaultdict(list)
    for r in contacts:
        e = (r["properties"].get("email") or "").strip().lower()
        if e: em[e].append(r["id"])
    for e, ids in em.items():
        if len(ids) > 1:
            out.append(F("data", "duplicate-contact-email", "high", "contacts", e, f"{len(ids)} contacts share this email (case-insensitive)", {"ids": ids}))
    noemail = [r["id"] for r in contacts if not (r["properties"].get("email") or "").strip()]
    if noemail:
        out.append(F("data", "contact-no-email", "medium", "contacts", f"{len(noemail)} records", "Contacts without an email cannot be de-duplicated by HubSpot's native key", {"sample": noemail[:20]}))
    # duplicate company domains / names
    dm = defaultdict(list); nm = defaultdict(list)
    for r in companies:
        dom = reg_domain(r["properties"].get("domain"))
        if dom: dm[dom].append(r["id"])
        n = norm_company(r["properties"].get("name"))
        if n: nm[n].append(r["id"])
    for dom, ids in dm.items():
        if len(ids) > 1:
            out.append(F("data", "duplicate-company-domain", "high", "companies", dom, f"{len(ids)} companies share this registered domain", {"ids": ids}))
    for n, ids in nm.items():
        if len(ids) > 1 and not all(i in dm.get(reg_domain(next(r for r in companies if r["id"] == i)["properties"].get("domain")), []) and len(dm.get(reg_domain(next(r for r in companies if r["id"] == i)["properties"].get("domain")), [])) > 1 for i in ids):
            out.append(F("data", "duplicate-company-name", "medium", "companies", n, f"{len(ids)} companies share this normalized name (suffixes and punctuation ignored)", {"ids": ids}))
    nodom = [r["id"] for r in companies if not reg_domain(r["properties"].get("domain"))]
    if nodom:
        out.append(F("data", "company-no-domain", "medium", "companies", f"{len(nodom)} records", "Companies without a domain cannot be matched by HubSpot's native company key", {"sample": nodom[:20]}))
    # orphans / association gaps
    orph = [r["id"] for r in contacts if r["id"] not in c2co]
    if orph:
        out.append(F("data", "contact-without-company", "medium", "contacts", f"{len(orph)} of {len(contacts)}", "Contacts with no associated company", {"sample": orph[:20]}))
    empty_co = [r["id"] for r in companies if r["id"] not in co2c]
    if empty_co:
        out.append(F("data", "company-without-contacts", "low", "companies", f"{len(empty_co)} of {len(companies)}", "Companies with no associated contacts", {"sample": empty_co[:20]}))
    multi = [k for k, v in c2co.items() if len(v) > 1]
    if multi:
        out.append(F("data", "contact-multiple-companies", "low", "contacts", f"{len(multi)} records", "Contacts associated with more than one company; confirm a primary exists", {"sample": multi[:20]}))
    # email domain vs associated company domain mismatch
    cdom = {r["id"]: reg_domain(r["properties"].get("domain")) for r in companies}
    mism = []
    for r in contacts:
        e = (r["properties"].get("email") or "").lower()
        if "@" not in e: continue
        ed = e.split("@", 1)[1]
        if ed in FREEMAIL: continue
        for co in c2co.get(r["id"], []):
            if cdom.get(co) and cdom[co] != ed and not ed.endswith("." + cdom[co]):
                mism.append({"contact": r["id"], "email_domain": ed, "company": co, "company_domain": cdom[co]})
    if mism:
        out.append(F("data", "email-domain-company-mismatch", "medium", "contacts", f"{len(mism)} records", "Contact's business email domain differs from the associated company's domain (possible mis-association or subsidiary)", {"sample": mism[:10]}))
    # completeness + lifecycle
    nolc = [r["id"] for r in contacts if not r["properties"].get("lifecyclestage")]
    if nolc:
        out.append(F("data", "missing-lifecycle-stage", "high", "contacts", f"{len(nolc)} of {len(contacts)}", "Records without a lifecycle stage are invisible to lifecycle reporting", {"sample": nolc[:20]}))
    noowner = [r["id"] for r in contacts if not r["properties"].get("hubspot_owner_id")]
    if noowner:
        out.append(F("data", "contact-no-owner", "low", "contacts", f"{len(noowner)} of {len(contacts)}", "Contacts without an owner", {"sample": noowner[:20]}))
    # deals
    now = datetime.now(timezone.utc)
    stage_closed = set()
    for o in ("deals",):
        for pl in load(d, f"pipelines_{o}"):
            for s in pl.get("stages", []):
                md = s.get("metadata") or {}
                if str(md.get("isClosed", "")).lower() == "true": stage_closed.add(s["id"])
    stale, nodate, noamt, noco = [], [], [], []
    for r in deals:
        pr = r["properties"]
        if pr.get("dealstage") in stage_closed: continue
        lm = parse_ts(pr.get("hs_lastmodifieddate") or r.get("updatedAt"))
        if lm and now - lm > timedelta(days=p["stale_days"]): stale.append(r["id"])
        cd = parse_ts(pr.get("closedate"))
        if not cd: nodate.append(r["id"])
        elif cd < now: nodate.append(r["id"])
        if not pr.get("amount"): noamt.append(r["id"])
        if r["id"] not in d2co: noco.append(r["id"])
    if stale: out.append(F("data", "stale-open-deals", "high", "deals", f"{len(stale)} open deals", f"No modification in {p['stale_days']}+ days [threshold is an Assumption]", {"sample": stale[:20]}))
    if nodate: out.append(F("data", "open-deals-no-or-past-close-date", "medium", "deals", f"{len(nodate)} open deals", "Open deals with no close date or a close date in the past", {"sample": nodate[:20]}))
    if noamt: out.append(F("data", "open-deals-no-amount", "medium", "deals", f"{len(noamt)} open deals", "Open deals without an amount", {"sample": noamt[:20]}))
    if noco: out.append(F("data", "deal-without-company", "medium", "deals", f"{len(noco)} deals", "Deals with no associated company", {"sample": noco[:20]}))
    return out


# ---------- governance ----------
def governance_checks(d, p):
    out = []
    owners = load(d, "owners")
    archived = {str(o["id"]) for o in owners if o.get("archived")}
    if archived:
        for obj in p["objects"]:
            recs = load(d, obj)
            hit = [r["id"] for r in recs if str(r["properties"].get("hubspot_owner_id") or "") in archived]
            if hit:
                out.append(F("governance", "records-owned-by-archived-owner", "high", obj, f"{len(hit)} records", "Records assigned to deactivated owners; routing and reporting gap", {"sample": hit[:20]}))
    users = load(d, "users")
    if users:
        sa = [u for u in users if u.get("superAdmin")]
        out.append(F("governance", "super-admin-count", "info", "users", "all", f"{len(sa)} super admins of {len(users)} users [review against your own sizing rule; HubSpot sets no limit]", {"super_admins": len(sa), "users": len(users)}))
    return out


def run(d, objects=None, min_records=20, low_fill=0.05, stale_days=90, workflow_review=100):
    d = Path(d)
    man = json.loads((d / "manifest.json").read_text()) if (d / "manifest.json").exists() else {}
    p = {"objects": objects or ["contacts", "companies", "deals", "tickets"], "min_records": min_records, "low_fill": low_fill, "stale_days": stale_days, "workflow_review": workflow_review}
    findings, fill = [], []
    s, fill = schema_checks(d, p); findings += s
    a, writers = automation_checks(d, p); findings += a
    findings += capture_checks(d, p, writers)
    findings += data_checks(d, p)
    findings += governance_checks(d, p)
    for k, v in (man.get("skipped") or {}).items():
        findings.append(F("coverage", "section-not-exported", "info", "export", k, f"Not exported: HTTP {v.get('status')} {v.get('why')}. Check scope/tier or do the manual check.", {}))
    (d / "findings.json").write_text(json.dumps(findings, indent=1, sort_keys=True))
    with (d / "findings.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["module", "check", "severity", "object", "item", "detail", "evidence"]); w.writeheader()
        for x in findings: w.writerow({**x, "evidence": json.dumps(x["evidence"], sort_keys=True)})
    with (d / "property_fill_rates.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["object", "property", "label", "type", "custom", "filled", "records", "fill_rate"]); w.writeheader(); w.writerows(fill)
    sev = Counter(x["severity"] for x in findings)
    mod = Counter(x["module"] for x in findings if x["severity"] != "info")
    lines = [f"# Step 0 analysis: {d.name}", "", f"Findings: {len(findings)} (high {sev['high']}, medium {sev['medium']}, low {sev['low']}, info {sev['info']})", "", "| Module | Findings (non-info) |", "|---|---|"]
    lines += [f"| {m} | {c} |" for m, c in sorted(mod.items())]
    lines += ["", "Thresholds (all [Assumption], tune per client): " + json.dumps({k: v for k, v in p.items() if k != "objects"}), "", "Manual checks still required: see manifest.json > manual_checks."]
    (d / "summary.md").write_text("\n".join(lines))
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export_dir")
    ap.add_argument("--min-records", type=int, default=20)
    ap.add_argument("--low-fill", type=float, default=0.05)
    ap.add_argument("--stale-days", type=int, default=90)
    ap.add_argument("--workflow-review", type=int, default=100)
    a = ap.parse_args()
    f = run(a.export_dir, None, a.min_records, a.low_fill, a.stale_days, a.workflow_review)
    print(f"{len(f)} findings -> {a.export_dir}/findings.csv, summary.md, property_fill_rates.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
