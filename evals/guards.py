"""The identifier guard: what refusing to merge charts that disagree on an
identifier buys, and what it costs.

    python scripts/fetch_data.py     # once
    python evals/guards.py

Arm C (multi-key blocking, domain comparators), the same thresholds the
README's merged-chart table uses, merged twice: plain transitive closure, and
closure with the guard in sameperson/cluster.py (guarded_merge). Writes
results/guards.json and prints the table that is in the README.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sameperson.cluster import chart_errors, guarded_chart_errors  # noqa: E402
from sameperson.datasets import load_febrl  # noqa: E402
from sameperson.score import score_all  # noqa: E402

RUNS = [
    ("febrl2", False, 0.62),
    ("febrl3", False, 0.62),
    ("febrl3", False, 0.66),
    ("febrl3_no_id", True, 0.64),
]


def main() -> int:
    rows = []
    for key, drop, t in RUNS:
        try:
            records = load_febrl(key.replace("_no_id", ""), drop_identifier=drop)
        except FileNotFoundError as e:
            print(e, file=sys.stderr)
            return 1
        scored = score_all(records, "multi", False)
        rows.append({"dataset": key, "threshold": t,
                     "plain": chart_errors(records, scored, t),
                     "guarded": guarded_chart_errors(records, scored, t)})
    os.makedirs("results", exist_ok=True)
    with open("results/guards.json", "w") as f:
        json.dump(rows, f, indent=2)
    print("| dataset | threshold | wrong pairs, plain | wrong pairs, guarded "
          "| split pairs, plain | split pairs, guarded | links refused "
          "| refused that were one person |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        p, g = r["plain"], r["guarded"]
        print(f"| {r['dataset']} | {r['threshold']:.2f} | {p['over_merge']:,} "
              f"| {g['over_merge']:,} | {p['under_merge']:,} | {g['under_merge']:,} "
              f"| {g['links_refused']:,} | {g['links_refused_same_person']:,} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
