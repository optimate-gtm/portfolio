#!/usr/bin/env python3
"""Offline merge plan + predicted 'after' metrics. No network. Writes out/merge_plan.json and out/d1_after_predicted.csv."""
import csv, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dedupe
ROOT = Path(__file__).resolve().parent.parent
contacts = json.loads((ROOT/"seed-data/contacts.json").read_text())
ids = json.loads((ROOT/"out/id_map.json").read_text())["contacts"]
plan = []
dropped = set()
for g in dedupe.find_duplicate_groups(contacts):
    keep = dedupe.survivor(contacts, g)
    for i in g:
        if i != keep:
            plan.append({"survivor": contacts[keep]["seed_id"], "survivor_id": ids[contacts[keep]["seed_id"]],
                         "merged": contacts[i]["seed_id"], "merged_id": ids[contacts[i]["seed_id"]]})
            dropped.add(i)
(ROOT/"out/merge_plan.json").write_text(json.dumps(plan, indent=1))
rows = [dict(c, properties=dedupe.standardize(c["properties"])) for c in contacts]
after = dedupe.metrics([c for i, c in enumerate(rows) if i not in dropped])
with open(ROOT/"out/d1_after_predicted.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["metric", "predicted_after"]); [w.writerow(kv) for kv in after.items()]
print(len(plan), "pairs"); print(after)
