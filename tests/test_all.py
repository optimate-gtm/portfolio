import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "seed-data"))
import dedupe  # noqa: E402
import generate_seed  # noqa: E402
import rebuild_pellandry as rb  # noqa: E402
import sanitize_check  # noqa: E402

COMPANIES, CONTACTS, DEALS, TRUTH = generate_seed.build()


class SeedTests(unittest.TestCase):
    def test_deterministic(self):
        again = generate_seed.build()
        self.assertEqual((COMPANIES, CONTACTS, DEALS, TRUTH), again)

    def test_counts_and_fictional_only(self):
        self.assertEqual((len(COMPANIES), len(CONTACTS), len(DEALS)), (60, 200, 25))
        self.assertEqual(len(TRUTH["duplicate_pairs"]), 30)
        emails = [c["properties"]["email"].lower() for c in CONTACTS]
        self.assertEqual(len(emails), len(set(emails)), "HubSpot rejects duplicate emails")
        self.assertTrue(all(e.endswith(".example.com") for e in emails))
        self.assertTrue(all(c["properties"]["domain"].endswith(".example.com") for c in COMPANIES))
        for c in CONTACTS:
            ph = c["properties"]["phone"]
            if ph:
                self.assertIn("555", ph)
        self.assertEqual(len({d["company_seed_id"] for d in DEALS}), 25)


class DedupeTests(unittest.TestCase):
    def test_groups_match_ground_truth_exactly(self):
        groups = dedupe.find_duplicate_groups(CONTACTS)
        found = {frozenset(CONTACTS[i]["seed_id"] for i in g) for g in groups}
        expected = {frozenset((a, b)) for a, b, _ in TRUTH["duplicate_pairs"]}
        self.assertEqual(found, expected)

    def test_survivor_is_the_original(self):
        for g in dedupe.find_duplicate_groups(CONTACTS):
            keep = CONTACTS[dedupe.survivor(CONTACTS, g)]["seed_id"]
            originals = {a for a, _, _ in TRUTH["duplicate_pairs"]}
            self.assertIn(keep, originals)

    def test_standardizers_idempotent_and_valid(self):
        for c in CONTACTS:
            once = dedupe.standardize(c["properties"])
            self.assertEqual(once, dedupe.standardize(once))
            self.assertEqual(dedupe.nonstandard_fields(once), [], c["seed_id"])

    def test_metrics_before_after(self):
        before = dedupe.metrics(CONTACTS)
        cleaned = [{"properties": dedupe.standardize(c["properties"])} for c in CONTACTS]
        after = dedupe.metrics(cleaned)
        self.assertEqual(before["duplicate_rows"], 30)
        self.assertGreater(before["nonstandard_cells"], 100)
        self.assertEqual(after["nonstandard_cells"], 0)
        self.assertEqual(after["missing_required_cells"], before["missing_required_cells"])
        self.assertEqual(after["duplicate_rows"], 30)  # merges are a separate, approved batch

    def test_score_bounds(self):
        for c in CONTACTS:
            s = dedupe.dq_score(c["properties"], True)
            self.assertTrue(0 <= s <= 100)


class SanitizeTests(unittest.TestCase):
    def _scan(self, text, blocklist=()):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x.md").write_text(text)
            return sanitize_check.scan(d, list(blocklist))

    def test_flags(self):
        self.assertTrue(self._scan("portal 12345678", ["12345678"]))
        self.assertTrue(self._scan("pat-" + "na1-12345678-1234-1234-1234-123456789012"))
        self.assertTrue(self._scan("contact real.person@" + "gmail.com"))
        self.assertTrue(self._scan("Authorization: " + "Bearer abcdefghijklmnop"))
        self.assertFalse(self._scan("contact jane.doe@acme.example"))
        self.assertFalse(self._scan("contact jane.doe@acme.example.com"))

    def test_repo_is_clean(self):
        self.assertEqual(sanitize_check.scan(ROOT), [])


class Mock(BaseHTTPRequestHandler):
    log, portal, counter = [], "999000111", [0]

    def _do(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else None
        Mock.log.append((self.command, self.path, body))
        out = {}
        if self.path == "/account-info/v3/details":
            out = {"portalId": int(Mock.portal)}
        elif self.path.endswith("/batch/create") and "/objects/" in self.path:
            res = []
            for item in body["inputs"]:
                Mock.counter[0] += 1
                res.append({"id": str(Mock.counter[0]), "properties": item["properties"]})
            out = {"results": res}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _do

    def log_message(self, *a):
        pass


class RebuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Mock)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        Mock.log.clear()
        Mock.counter[0] = 0
        Mock.portal = "999000111"
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.envfile = Path(self.tmp.name) / ".env"
        self.envfile.write_text("HUBSPOT_TOKEN=test-token\nHUBSPOT_PORTAL_ID=999000111\n"
                                "HUBSPOT_FORBIDDEN_PORTAL_IDS=999000222\n")
        p = mock.patch.object(rb, "OUT", Path(self.tmp.name) / "out")
        p.start()
        self.addCleanup(p.stop)
        e = mock.patch.dict(os.environ)
        e.start()
        self.addCleanup(e.stop)
        for k in ("HUBSPOT_TOKEN", "HUBSPOT_PORTAL_ID", "HUBSPOT_FORBIDDEN_PORTAL_IDS"):
            os.environ.pop(k, None)

    def run_rb(self, *args):
        return rb.main([*args, "--base-url", self.url, "--env-file", str(self.envfile)])

    def writes(self):
        return [x for x in Mock.log if x[0] != "GET"]

    def test_seed_counts_and_guard_before_every_write(self):
        self.assertEqual(self.run_rb("seed"), 0)
        created = {}
        for m, path, body in self.writes():
            if "/batch/create" in path and "/objects/" in path:
                obj = path.split("/objects/")[1].split("/")[0]
                created[obj] = created.get(obj, 0) + len(body["inputs"])
        self.assertEqual(created, {"companies": 60, "contacts": 200, "deals": 25})
        for i, (m, path, _) in enumerate(Mock.log):
            if m != "GET":
                self.assertEqual(Mock.log[i - 1][:2], ("GET", "/account-info/v3/details"))
        self.assertEqual(self.run_rb("seed"), 3, "re-seeding is refused")

    def test_wrong_account_writes_nothing(self):
        Mock.portal = "999000333"
        self.assertEqual(self.run_rb("seed"), 3)
        self.assertEqual(self.writes(), [])

    def test_forbidden_account_writes_nothing(self):
        self.envfile.write_text("HUBSPOT_TOKEN=t\nHUBSPOT_PORTAL_ID=999000222\n"
                                "HUBSPOT_FORBIDDEN_PORTAL_IDS=999000222\n")
        Mock.portal = "999000222"
        self.assertEqual(self.run_rb("seed"), 3)
        self.assertEqual(self.writes(), [])

    def test_dry_run_makes_no_requests(self):
        self.assertEqual(self.run_rb("seed", "--dry-run"), 0)
        self.assertEqual(Mock.log, [])

    def test_clean_then_merge_needs_confirmation(self):
        self.run_rb("seed")
        Mock.log.clear()
        self.assertEqual(self.run_rb("clean"), 0)
        updates = [b for m, p, b in self.writes() if p.endswith("contacts/batch/update")]
        props = [i["properties"] for b in updates for i in b["inputs"]]
        self.assertEqual(len(props), 200)
        self.assertTrue(all("dq_flags" in p and "dq_score" in p for p in props))
        Mock.log.clear()
        self.assertEqual(self.run_rb("merge"), 3)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.run_rb("merge", "--confirm-merge"), 0)
        merges = [x for x in self.writes() if x[1].endswith("/contacts/merge")]
        self.assertEqual(len(merges), 30)


if __name__ == "__main__":
    unittest.main()
