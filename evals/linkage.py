"""Two-system linkage on FEBRL dataset 4: the numbers in the README's
"Linking two systems" section.

    python scripts/fetch_data.py     # once
    python evals/linkage.py

File A holds 5,000 originals, file B one corrupted copy of each. Every
person is in both files, making the constraint consistent with the true
links, though greedy assignment can still err. The partial-overlap rows keep the same records but
drop people so that the shared people are 50% or 20% of the original union. Those are
66.7% and 33.3% of each retained file respectively.

The grid starts at 0.30, lower than evals/run.py, because with the
one-to-one constraint on full overlap the best threshold sits at the floor
of any grid that starts higher.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sameperson.datasets import load_febrl4
from sameperson.linkage import (
    evaluate,
    one_to_one,
    partial_overlap,
    score_cross,
    sweep_links,
    true_cross_pairs,
)

THRESHOLDS = [round(0.30 + 0.02 * i, 2) for i in range(35)]
RATIOS = (1, 10, 50, 100)
SHARED = (1.0, 0.5, 0.2)


def main() -> int:
    out = {"thresholds": THRESHOLDS, "runs": {}}
    try:
        full = {d: load_febrl4(drop_identifier=d) for d in (False, True)}
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    tuned_on_full = {}
    for drop, (left0, right0) in full.items():
        for shared in SHARED:
            left, right = ((left0, right0) if shared == 1.0
                           else partial_overlap(left0, right0, shared))
            key = f"{'no_id' if drop else 'with_id'}_shared_{int(shared * 100)}"
            res = evaluate(left, right, THRESHOLDS, RATIOS)
            res["records"] = [len(left), len(right)]
            if shared == 1.0:
                tuned_on_full[drop] = res["one_to_one"]["operating_points"]["50"]["threshold"]
            else:
                # What happens if the threshold chosen on the full-overlap
                # file is used on files that only partly overlap.
                t = tuned_on_full[drop]
                links = one_to_one(score_cross(left, right))
                res["one_to_one_at_full_overlap_threshold"] = sweep_links(
                    links, true_cross_pairs(left, right), [t])[0]
            out["runs"][key] = res

    os.makedirs("results", exist_ok=True)
    with open("results/linkage.json", "w") as f:
        json.dump(out, f, indent=2)

    print(f"{'run':20s} {'recall':>7s}   {'links':10s} "
          f"{'thr':>5s} {'over':>5s} {'under':>6s}   (1 over : 50 under)")
    for key, r in out["runs"].items():
        for lab in ("all_links", "one_to_one"):
            op = r[lab]["operating_points"]["50"]
            print(f"{key:20s} {r['blocking_recall']:7.3f}   {lab:10s} "
                  f"{op['threshold']:5.2f} {op['over_merge']:5d} {op['under_merge']:6d}")
        if "one_to_one_at_full_overlap_threshold" in r:
            x = r["one_to_one_at_full_overlap_threshold"]
            print(f"{'':20s} {'':7s}   {'1:1, full-overlap thr':22s}"
                  f" {x['threshold']:.2f} -> over {x['over_merge']}, under {x['under_merge']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
