"""Linking two systems, not deduplicating one.

febrl1-3 are one file matched against itself. The cross-organisation case
is different: two systems (two hospitals, a plan and a provider), each
already deduplicated, and the job is to say which record in A is which
record in B. FEBRL dataset 4 is exactly that: 5,000 originals in one file
and one corrupted copy of each in the other.

Two things change.

1. Only cross-file pairs are candidates. A pair inside file A is never a
   question, because each file is assumed clean.
2. A one-to-one constraint becomes available. If each person is in each
   file at most once, a record in A can link to at most one record in B.
   Greedy assignment (best score first, each record used once) is the
   simplest way to apply it, and it is what this module measures: how many
   wrong links the constraint removes, and what it costs in missed ones.

The one-to-one assumption is a property of these files, not of real
systems. A real registry that has not been deduplicated breaks it, and then
the constraint turns a duplicate in B into a guaranteed under-merge. That is
why the unconstrained numbers are always reported beside it.
"""

from __future__ import annotations

from collections import defaultdict

from .generate import Record
from .harm import threshold_for_harm_ratio
from .score import blocking_keys, score_pair, score_pair_naive

MAX_BLOCK_SIDE = 200


def cross_candidates(left: list[Record], right: list[Record],
                     mode: str = "multi") -> set[tuple[str, str]]:
    """Pairs (a, b) with a from `left` and b from `right` that share a key.

    A block is dropped when either side has more than MAX_BLOCK_SIDE
    records, mirroring the single-file cap in score.candidate_pairs.
    """
    li: dict[str, list[str]] = defaultdict(list)
    ri: dict[str, list[str]] = defaultdict(list)
    for r in left:
        for k in blocking_keys(r, mode):
            li[k].append(r.record_id)
    for r in right:
        for k in blocking_keys(r, mode):
            ri[k].append(r.record_id)
    pairs: set[tuple[str, str]] = set()
    for k, lids in li.items():
        rids = ri.get(k)
        if not rids:
            continue
        if len(lids) > MAX_BLOCK_SIDE or len(rids) > MAX_BLOCK_SIDE:
            continue
        for a in lids:
            for b in rids:
                pairs.add((a, b))
    return pairs


def true_cross_pairs(left: list[Record], right: list[Record]
                     ) -> set[tuple[str, str]]:
    by_person: dict[str, list[str]] = defaultdict(list)
    for r in right:
        by_person[r.person_id].append(r.record_id)
    return {(a.record_id, b) for a in left for b in by_person.get(a.person_id, [])}


def score_cross(left: list[Record], right: list[Record], mode: str = "multi",
                naive: bool = False) -> list[tuple[str, str, float]]:
    by_id = {r.record_id: r for r in left + right}
    fn = score_pair_naive if naive else score_pair
    return [(a, b, fn(by_id[a], by_id[b]))
            for a, b in sorted(cross_candidates(left, right, mode))]


def one_to_one(scored: list[tuple[str, str, float]]
               ) -> list[tuple[str, str, float]]:
    """Greedy assignment: highest score first, each record used once.

    Ties are broken by record ids so the result does not depend on input
    order. Because pairs are visited in score order, the links kept at a
    threshold t are exactly the links kept with no threshold, filtered to
    score >= t, so one pass serves every threshold.
    """
    used_a: set[str] = set()
    used_b: set[str] = set()
    kept = []
    for a, b, s in sorted(scored, key=lambda x: (-x[2], x[0], x[1])):
        if a in used_a or b in used_b:
            continue
        used_a.add(a)
        used_b.add(b)
        kept.append((a, b, s))
    return kept


def sweep_links(links: list[tuple[str, str, float]], truth: set[tuple[str, str]],
                thresholds: list[float]) -> list[dict]:
    """Over- and under-merges at each threshold, in record pairs.

    Under-merge counts every true pair not linked, so pairs lost to
    blocking and pairs dropped by the one-to-one constraint are both in it.
    """
    rows = []
    for t in thresholds:
        linked = {(a, b) for a, b, s in links if s >= t}
        over = len(linked - truth)
        under = len(truth - linked)
        rows.append({"threshold": round(t, 3), "over_merge": over,
                     "under_merge": under})
    return rows


def evaluate(left: list[Record], right: list[Record], thresholds: list[float],
             ratios=(1, 10, 50, 100), mode: str = "multi",
             naive: bool = False) -> dict:
    truth = true_cross_pairs(left, right)
    cands = cross_candidates(left, right, mode)
    scored = score_cross(left, right, mode, naive)
    reachable = len(truth & cands)
    out = {
        "mode": mode,
        "naive_comparators": naive,
        "true_pairs": len(truth),
        "candidate_pairs": len(cands),
        "blocking_recall": reachable / len(truth) if truth else 0.0,
        "true_pairs_lost_to_blocking": len(truth) - reachable,
    }
    for label, links in (("all_links", scored), ("one_to_one", one_to_one(scored))):
        rows = sweep_links(links, truth, thresholds)
        out[label] = {
            "sweep": rows,
            "operating_points": {str(r): threshold_for_harm_ratio(rows, r)
                                 for r in ratios},
        }
    return out


def partial_overlap(left: list[Record], right: list[Record], shared: float,
                    seed: int = 0) -> tuple[list[Record], list[Record]]:
    """Keep only `shared` of the people in both files; split the rest evenly
    so each file also holds people the other has never seen.

    FEBRL4 has every person in both files, which is the one situation where
    a one-to-one constraint cannot hurt. Two real systems share some of
    their people, not all of them. Here the unshared records are still in
    the files, with no true partner, and any link they get is wrong.
    """
    import random
    people = sorted({r.person_id for r in left} & {r.person_id for r in right})
    rng = random.Random(seed)
    rng.shuffle(people)
    n_shared = round(len(people) * shared)
    both = set(people[:n_shared])
    rest = people[n_shared:]
    only_left = set(rest[: len(rest) // 2])
    only_right = set(rest[len(rest) // 2:])
    return ([r for r in left if r.person_id in both | only_left],
            [r for r in right if r.person_id in both | only_right])
