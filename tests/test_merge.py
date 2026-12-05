import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import pytest
import rebuild_pellandry as rp


class Rec:
    dry = True
    calls = 0
    def __init__(self): self.sent = []
    def write(self, method, path, body): self.sent.append((method, path, body))


def test_merge_requires_confirmation():
    with pytest.raises(rp.Abort):
        rp.stage_merge(Rec(), False)


def test_merge_payloads_match_computed_pairs(tmp_path, monkeypatch):
    """Hermetic: builds a fake id map in a temp dir, so it passes on a fresh clone (out/ is gitignored)."""
    import dedupe
    _, contacts, _ = rp.load_seed()
    ids = {"contacts": {c["seed_id"]: str(7000000 + n) for n, c in enumerate(contacts)}}
    (tmp_path / "id_map.json").write_text(json.dumps(ids))
    monkeypatch.setattr(rp, "OUT", tmp_path)
    want = set()
    for group in dedupe.find_duplicate_groups(contacts):
        keep = dedupe.survivor(contacts, group)
        for i in group:
            if i != keep:
                want.add((ids["contacts"][contacts[keep]["seed_id"]], ids["contacts"][contacts[i]["seed_id"]]))
    r = Rec()
    rp.stage_merge(r, True)
    got = {(b["primaryObjectId"], b["objectIdToMerge"]) for _, _, b in r.sent}
    assert len(r.sent) == len(want) == 30
    assert got == want
    assert all(m == "POST" and p == "/crm/v3/objects/contacts/merge" for m, p, _ in r.sent)
    assert all(a != b for a, b in got)
