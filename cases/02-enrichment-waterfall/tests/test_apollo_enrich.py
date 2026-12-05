import json, sys
from pathlib import Path
CASE = Path(__file__).resolve().parent.parent  # cases/02-enrichment-waterfall
sys.path.insert(0, str(CASE / "scripts"))
import pytest
import apollo_enrich as ae

DOMS = ["a-co.example", "b-co.example", "c-co.example"]


def mk(status=200, calls=None, extra=None):
    def t(url, headers):
        if calls is not None:
            calls.append((url, dict(headers)))
        org = {"name": "A Co", "primary_domain": "a-co.example", "industry": "x", "estimated_num_employees": 5,
               "country": "US", "phone": "SECRET-PHONE", "people": [{"email": "p@q.example"}]}
        org.update(extra or {})
        return status, json.dumps({"organization": org}).encode()
    return t


def test_plan_needs_no_key_or_network(tmp_path):
    led = ae.run("plan", DOMS, tmp_path, "", transport=None, log=lambda *_: None)
    assert led["spent_estimate"] == 0


def test_test_mode_one_call_only_and_whitelist(tmp_path):
    calls = []
    ae.run("test", DOMS, tmp_path, "k", transport=mk(calls=calls), log=lambda *_: None)
    assert len(calls) == 1 and calls[0][0].startswith(ae.ENDPOINT)
    csv_text = (tmp_path / "apollo_results.csv").read_text()
    assert "SECRET-PHONE" not in csv_text and "p@q.example" not in csv_text
    keys = json.loads((tmp_path / "apollo_schema_keys.json").read_text())
    assert "phone" in keys["organization"] and "SECRET-PHONE" not in json.dumps(keys)
    assert json.loads((tmp_path / "apollo_ledger.json").read_text())["test_ok"] is True


def test_run_refused_without_test(tmp_path):
    with pytest.raises(SystemExit, match="no successful test"):
        ae.run("run", DOMS, tmp_path, "k", transport=mk(), log=lambda *_: None)


def test_cap_stops_and_resume_skips_done(tmp_path):
    ae.run("test", DOMS, tmp_path, "k", transport=mk(), log=lambda *_: None)
    calls = []
    led = ae.run("run", DOMS, tmp_path, "k", transport=mk(calls=calls), cap=2, pause=0, sleep=lambda *_: None, log=lambda *_: None)
    assert len(calls) == 1 and led["spent_estimate"] == 2
    calls2 = []
    ae.run("run", DOMS, tmp_path, "k", transport=mk(calls=calls2), cap=5, pause=0, sleep=lambda *_: None, log=lambda *_: None)
    assert len(calls2) == 1  # third domain only; first two already done


def test_auth_error_stops_and_records_nothing(tmp_path):
    with pytest.raises(SystemExit, match="HTTP 403"):
        ae.run("test", DOMS, tmp_path, "k", transport=mk(status=403), log=lambda *_: None)
    assert not (tmp_path / "apollo_results.csv").exists()


def test_cap_above_hard_cap_refused(tmp_path):
    with pytest.raises(SystemExit, match="hard cap"):
        ae.run("plan", DOMS, tmp_path, "", cap=151, log=lambda *_: None)


def test_key_never_in_outputs(tmp_path):
    ae.run("test", DOMS, tmp_path, "SUPERSECRETKEY", transport=mk(), log=lambda *_: None)
    for p in tmp_path.iterdir():
        assert "SUPERSECRETKEY" not in p.read_text()
