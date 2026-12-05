import json, os, sys, re
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import pytest
import step0_export as ex
import step0_analyze as an


# Mock portal IDs come from the environment so no real ID lives in the repo.
TEST_PORTAL = os.environ.get("TEST_PORTAL_ID", "REPLACE_TEST_PORTAL_ID")
WRONG_PORTAL = os.environ.get("WRONG_PORTAL_ID", "REPLACE_WRONG_PORTAL_ID")

# ---------- mock HubSpot ----------
def mk_transport(log, portal=TEST_PORTAL, deny=()):
    props = {
        "contacts": [
            {"name": "email", "label": "Email", "type": "string", "hubspotDefined": True},
            {"name": "lifecyclestage", "label": "Lifecycle Stage", "type": "enumeration", "hubspotDefined": True,
             "options": [{"label": "Lead", "value": "lead"}, {"label": "Customer", "value": "customer"}]},
            {"name": "hubspot_owner_id", "label": "Owner", "type": "string", "hubspotDefined": True},
            {"name": "lead_src", "label": "Lead Source", "type": "string", "hubspotDefined": False},
            {"name": "lead_source_custom", "label": "Lead Source", "type": "string", "hubspotDefined": False},
            {"name": "never_used", "label": "Legacy Flag", "type": "string", "hubspotDefined": False},
            {"name": "industry_pick", "label": "Industry", "type": "enumeration", "hubspotDefined": False,
             "options": [{"label": "Software", "value": "sw"}, {"label": "software", "value": "sw2"}]},
        ],
        "companies": [
            {"name": "name", "label": "Name", "type": "string", "hubspotDefined": True},
            {"name": "domain", "label": "Domain", "type": "string", "hubspotDefined": True},
        ],
        "deals": [
            {"name": "dealstage", "label": "Stage", "type": "enumeration", "hubspotDefined": True},
            {"name": "amount", "label": "Amount", "type": "number", "hubspotDefined": True},
            {"name": "closedate", "label": "Close", "type": "datetime", "hubspotDefined": True},
        ],
        "tickets": [],
    }
    contacts = [{"id": str(i), "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
                 "properties": {"email": e, "lifecyclestage": lc, "hubspot_owner_id": ow, "industry_pick": ip, "lead_src": "x" if i % 2 else ""}}
                for i, (e, lc, ow, ip) in enumerate([
                    ("a@acme.example.com", "lead", "7", "sw"), ("A@Acme.example.com", "", "9", "bogus"), ("b@mail.example.com", "customer", "7", ""),
                    ("c@other.example.com", "lead", "", ""),
                ] + [(f"u{i}@z{i}.example.com", "lead", "7", "") for i in range(20)], start=1)]
    companies = [
        {"id": "100", "createdAt": None, "updatedAt": None, "properties": {"name": "Acme Inc", "domain": "acme.example.com"}},
        {"id": "101", "createdAt": None, "updatedAt": None, "properties": {"name": "ACME, Inc.", "domain": "www.acme.example.com"}},
        {"id": "102", "createdAt": None, "updatedAt": None, "properties": {"name": "NoDomain", "domain": ""}},
    ]
    deals = [{"id": "500", "createdAt": None, "updatedAt": "2025-01-01T00:00:00Z",
              "properties": {"dealstage": "open", "amount": "", "closedate": "", "hs_lastmodifieddate": "2025-01-01T00:00:00Z"}}]
    data = {"contacts": contacts, "companies": companies, "deals": deals, "tickets": []}
    flows = [
        {"id": "1", "name": "Set LS A", "isEnabled": True, "objectTypeId": "0-1",
         "enrollmentCriteria": {"eventFilterBranches": [{"filters": [{"property": "lead_src"}]}]},
         "actions": [{"actionId": "1", "actionTypeId": "0-5", "fields": {"property_name": "lifecyclestage", "value": {"staticValue": "lead"}}}]},
        {"id": "2", "name": "Set LS B", "isEnabled": True, "objectTypeId": "0-1",
         "enrollmentCriteria": {"eventFilterBranches": [{"filters": [{"property": "lifecyclestage"}]}]},
         "actions": [{"actionId": "1", "actionTypeId": "0-5", "fields": {"property_name": "lifecyclestage", "value": {"staticValue": "customer"}}},
                     {"actionId": "2", "actionTypeId": "0-5", "fields": {"property_name": "lead_src"}}]},
    ]
    forms = [{"id": "f1", "name": "Contact", "archived": False, "fieldGroups": [{"fields": [
        {"name": "email", "label": "Email"}, {"name": "lead_src", "label": "Source"}, {"name": "ghost_prop", "label": "Ghost"}]}]},
        {"id": "f2", "name": "Demo", "archived": False, "fieldGroups": [{"fields": [{"name": "lead_source_custom", "label": "Source"}]}]}]

    def t(method, url, body):
        path = re.sub(r"^https://api.hubapi.com", "", url).split("?")[0]
        log.append((method, path))
        for d in deny:
            if path.startswith(d): return 403, {"message": "missing scope or tier"}, {}
        if path == "/account-info/v3/details": return 200, {"portalId": int(portal) if str(portal).isdigit() else portal, "accountType": "DEVELOPER_TEST"}, {}
        m = re.match(r"^/crm/v3/properties/(\w+)$", path)
        if m: return 200, {"results": props[m.group(1)]}, {}
        if re.match(r"^/crm/v3/properties/\w+/groups$", path): return 200, {"results": []}, {}
        m = re.match(r"^/crm/v3/objects/(\w+)$", path)
        if m:
            recs = data[m.group(1)]
            q = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&")) if "?" in url else {}
            after = int(q.get("after", 0)); lim = int(q.get("limit", 100))
            page = recs[after:after + lim]
            names = set(q.get("properties", "").replace("%2C", ",").split(","))
            out = [{**r, "properties": {k: v for k, v in r["properties"].items() if k in names}} for r in page]
            nxt = {"paging": {"next": {"after": str(after + lim)}}} if after + lim < len(recs) else {}
            return 200, {"results": out, **nxt}, {}
        m = re.match(r"^/crm/v4/associations/(\w+)/(\w+)/batch/read$", path)
        if m:
            a, b = m.groups()
            res = []
            for i in body["inputs"]:
                if a == "contacts" and b == "companies" and i["id"] in ("1", "2"):
                    res.append({"from": {"id": i["id"]}, "to": [{"toObjectId": 100, "associationTypes": [{"label": "Primary"}]}]})
            return 200, {"results": res}, {}
        if path.startswith("/crm/v3/pipelines/"): return 200, {"results": [{"id": "p", "label": "Sales", "stages": [{"id": "open", "label": "Open", "displayOrder": 0, "metadata": {"isClosed": "false"}}]}]}, {}
        if path == "/crm/v3/owners":
            arch = "archived=true" in url
            return 200, {"results": [{"id": "9", "email": "gone@x.example.com", "archived": True}] if arch else [{"id": "7", "email": "me@x.example.com", "archived": False}]}, {}
        if path == "/settings/v3/users/teams": return 200, {"results": []}, {}
        if path == "/settings/v3/users": return 200, {"results": [{"id": "1", "email": "a@x.example.com", "superAdmin": True}, {"id": "2", "email": "b@x.example.com", "superAdmin": True}]}, {}
        if path == "/automation/v4/flows": return 200, {"results": [{"id": f["id"]} for f in flows]}, {}
        if path == "/automation/v4/flows/batch/read": return 200, {"results": flows}, {}
        if path == "/marketing/v3/forms": return 200, {"results": forms}, {}
        if path == "/crm/v3/lists/search": return 200, {"lists": [{"listId": "1", "name": "L", "objectTypeId": "0-1", "processingType": "DYNAMIC"}], "hasMore": False}, {}
        if path.startswith("/crm/v3/limits/"): return 404, {"message": "nope"}, {}
        if path.startswith("/account-info/v3/activity"): return 403, {"message": "Enterprise only"}, {}
        return 404, {"message": f"unmocked {path}"}, {}
    return t


def do_export(tmp_path, **kw):
    log = []
    c = ex.Client(mk_transport(log, **kw), sleep=0)
    m = ex.run(c, tmp_path / "exp", ["contacts", "companies", "deals", "tickets"], expect_portal=TEST_PORTAL, log=lambda *_: None, portal_id=TEST_PORTAL)
    return log, m, tmp_path / "exp"


# ---------- read-only guarantees ----------
def test_no_write_verbs_ever_sent(tmp_path):
    log, m, _ = do_export(tmp_path)
    assert {v for v, _ in log} <= {"GET", "POST"}
    posts = {p for v, p in log if v == "POST"}
    assert all(any(r.match(p) for r in ex.READ_POST_ALLOWLIST) for p in posts)


@pytest.mark.parametrize("method,path", [
    ("PATCH", "/crm/v3/objects/contacts/1"), ("DELETE", "/crm/v3/objects/contacts/1"), ("PUT", "/crm/v3/properties/contacts/x"),
    ("POST", "/crm/v3/objects/contacts"), ("POST", "/crm/v3/objects/contacts/merge"), ("POST", "/crm/v3/objects/contacts/batch/archive"),
    ("POST", "/crm/v3/properties/contacts"), ("POST", "/automation/v4/flows"), ("POST", "/crm/v3/exports/export/async"),
])
def test_writes_are_blocked_before_any_request(method, path):
    sent = []
    c = ex.Client(lambda *a: sent.append(a) or (200, {}, {}), sleep=0)
    with pytest.raises(ex.ReadOnlyViolation):
        c.request(method, path, body={})
    assert sent == []


def test_wrong_portal_stops_before_exporting(tmp_path):
    log = []
    c = ex.Client(mk_transport(log, portal=WRONG_PORTAL), sleep=0)
    with pytest.raises(SystemExit, match="expected " + re.escape(TEST_PORTAL)):
        ex.run(c, tmp_path / "exp", ["contacts"], expect_portal=TEST_PORTAL, log=lambda *_: None, portal_id=TEST_PORTAL)
    assert not any(p.startswith("/crm/v3/objects") for _, p in log)


def _no_object_reads(log):
    return not any(p.startswith("/crm/") or p.startswith("/automation") for _, p in log)


def test_refuses_when_portal_id_unset(tmp_path):
    for unset in (None, "", "  "):
        log = []
        c = ex.Client(mk_transport(log), sleep=0)
        with pytest.raises(SystemExit, match="HUBSPOT_PORTAL_ID is not set"):
            ex.run(c, tmp_path / "exp", ["contacts"], log=lambda *_: None, portal_id=unset)
        assert log == []


def test_refuses_when_portal_id_is_forbidden(tmp_path):
    log = []
    c = ex.Client(mk_transport(log), sleep=0)
    with pytest.raises(SystemExit, match="FORBIDDEN"):
        ex.run(c, tmp_path / "exp", ["contacts"], log=lambda *_: None,
               portal_id=TEST_PORTAL, forbidden=["other", TEST_PORTAL])
    assert log == []


def test_refuses_when_portal_cannot_be_verified(tmp_path):
    log = []
    c = ex.Client(mk_transport(log, deny=("/account-info",)), sleep=0)
    with pytest.raises(SystemExit, match="cannot verify"):
        ex.run(c, tmp_path / "exp", ["contacts"], log=lambda *_: None, portal_id=TEST_PORTAL)
    assert _no_object_reads(log)


def test_refuses_when_key_belongs_to_a_different_portal(tmp_path):
    log = []
    c = ex.Client(mk_transport(log, portal=WRONG_PORTAL), sleep=0)
    with pytest.raises(SystemExit, match="HUBSPOT_PORTAL_ID"):
        ex.run(c, tmp_path / "exp", ["contacts"], log=lambda *_: None, portal_id=TEST_PORTAL)
    assert _no_object_reads(log)


def test_refuses_when_key_account_is_forbidden_even_if_it_matches(tmp_path):
    log = []
    c = ex.Client(mk_transport(log, portal=WRONG_PORTAL), sleep=0)
    with pytest.raises(SystemExit):
        ex.run(c, tmp_path / "exp", ["contacts"], log=lambda *_: None,
               portal_id=WRONG_PORTAL, forbidden=[WRONG_PORTAL])
    assert _no_object_reads(log)


def test_expect_portal_is_an_extra_check_only(tmp_path):
    log = []
    c = ex.Client(mk_transport(log), sleep=0)
    with pytest.raises(SystemExit, match="expected"):
        ex.run(c, tmp_path / "exp", ["contacts"], expect_portal=WRONG_PORTAL, log=lambda *_: None, portal_id=TEST_PORTAL)
    assert _no_object_reads(log)


def test_token_is_not_written_anywhere(tmp_path, monkeypatch):
    _, _, out = do_export(tmp_path)
    blob = "".join(p.read_text() for p in out.rglob("*") if p.is_file())
    assert "Bearer" not in blob and "pat-" not in blob


# ---------- export behaviour ----------
def test_export_writes_json_and_csv_and_manifest(tmp_path):
    _, m, out = do_export(tmp_path)
    for f in ["json/contacts.json", "csv/contacts.csv", "json/properties_contacts.json", "json/workflows.json", "json/forms.json",
              "json/associations.json", "json/owners.json", "json/lists.json", "manifest.json"]:
        assert (out / f).exists(), f
    assert m["sections"]["objects"]["contacts"] == 24
    assert m["read_only"] is True and m["manual_checks"]


def test_tier_or_scope_gaps_are_recorded_not_fatal(tmp_path):
    _, m, _ = do_export(tmp_path, deny=("/automation",))
    assert "workflows" in m["skipped"] and m["skipped"]["workflows"]["status"] == 403
    assert "audit-logs (Enterprise only)" in m["skipped"]
    assert "objects" in m["sections"]


def test_pagination_merges_property_chunks_by_id(tmp_path):
    big = [{"name": f"p{i}_" + "x" * 40, "label": f"P{i}", "type": "string"} for i in range(400)]
    chunks = list(ex.prop_chunks([p["name"] for p in big]))
    assert len(chunks) > 1 and sorted(sum(chunks, [])) == sorted(p["name"] for p in big)
    assert all(sum(len(n) + 1 for n in c) < ex.MAX_URL_PROPS_CHARS for c in chunks)


def test_association_batches_capped_at_1000():
    calls = []
    c = ex.Client(lambda m, u, b: calls.append(len(b["inputs"])) or (200, {"results": []}, {}), sleep=0)
    ex.export_associations(c, "contacts", "companies", [str(i) for i in range(2500)])
    assert calls == [1000, 1000, 500]


def test_retries_on_429_then_succeeds():
    seq = [(429, {}, {"Retry-After": "0"}), (200, {"results": []}, {})]
    c = ex.Client(lambda *a: seq.pop(0), sleep=0)
    assert c.get("/crm/v3/owners") == {"results": []}


# ---------- analysis ----------
@pytest.fixture
def findings(tmp_path):
    _, _, out = do_export(tmp_path)
    return an.run(out, min_records=20), out


def has(fs, check, item_sub=None):
    return [f for f in fs if f["check"] == check and (item_sub is None or item_sub in f["item"])]


def test_duplicate_email_case_insensitive(findings):
    assert has(findings[0], "duplicate-contact-email", "a@acme.example.com")


def test_duplicate_company_domain_ignores_www(findings):
    assert has(findings[0], "duplicate-company-domain", "acme.example.com")


def test_duplicate_company_name_ignores_suffix_and_punctuation(findings):
    # same name AND same domain is already reported as a domain duplicate; name check must not double count
    assert not has(findings[0], "duplicate-company-name")


def test_unused_and_overlapping_properties(findings):
    fs = findings[0]
    assert has(fs, "unused-property", "never_used")
    assert has(fs, "duplicate-label", "lead_src")


def test_picklist_drift(findings):
    fs = findings[0]
    assert has(fs, "picklist-near-duplicate-options", "industry_pick")
    assert has(fs, "picklist-values-not-in-options", "industry_pick")


def test_multiple_workflow_writers_and_loop(findings):
    fs = findings[0]
    mw = has(fs, "multiple-writers", "lifecyclestage")
    assert mw and set(mw[0]["evidence"]["workflows"]) == {"Set LS A", "Set LS B"}


def test_cross_trigger_loop_detected(findings):
    # A writes lifecyclestage, B triggers on it; B writes lead_src, A triggers on it
    assert has(findings[0], "cross-trigger-loop-risk")


def test_form_mapping_conflicts(findings):
    fs = findings[0]
    assert has(fs, "form-field-unmapped-property", "Contact")
    assert has(fs, "same-label-different-properties", "source")
    assert has(fs, "form-and-workflow-write-same-property", "lead_src")


def test_missing_lifecycle_orphans_and_stale_deals(findings):
    fs = findings[0]
    assert has(fs, "missing-lifecycle-stage")
    assert has(fs, "contact-without-company")
    assert has(fs, "stale-open-deals") and has(fs, "open-deals-no-amount")
    assert has(fs, "company-no-domain")


def test_archived_owner_and_super_admin_count(findings):
    fs = findings[0]
    assert [f for f in fs if f["check"] == "records-owned-by-archived-owner" and f["object"] == "contacts"]
    sa = has(fs, "super-admin-count")
    assert sa and sa[0]["evidence"]["super_admins"] == 2


def test_gaps_are_surfaced_as_findings(tmp_path):
    _, _, out = do_export(tmp_path, deny=("/automation",))
    fs = an.run(out, min_records=20)
    assert any(f["check"] == "section-not-exported" and f["item"] == "workflows" for f in fs)


def test_outputs_written(findings):
    _, out = findings
    for f in ["findings.json", "findings.csv", "summary.md", "property_fill_rates.csv"]:
        assert (out / f).exists()
