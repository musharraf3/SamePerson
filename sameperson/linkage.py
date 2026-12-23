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


def _id_map(records: list[Record], side: str) -> dict[str, Record]:
    by_id = {r.record_id: r for r in records}
    if len(by_id) != len(records) or any(not k.strip() for k in by_id):
        raise ValueError(f"{side} file requires unique nonempty record IDs")
    return by_id


def cross_candidates(left: list[Record], right: list[Record],
                     mode: str = "multi") -> set[tuple[str, str]]:
    """Pairs (a, b) with a from `left` and b from `right` that share a key.

    A block is dropped when either side has more than MAX_BLOCK_SIDE
    records, mirroring the single-file cap in score.candidate_pairs.
    """
    _id_map(left, 'left')
    _id_map(right, 'right')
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
    _id_map(left, 'left')
    _id_map(right, 'right')
    if any(not r.truth_known or not r.person_id.strip() for r in left + right):
        raise ValueError("cross-file error rates require complete person ground truth in both files")
    by_person: dict[str, list[str]] = defaultdict(list)
    for r in right:
        by_person[r.person_id].append(r.record_id)
    return {(a.record_id, b) for a in left for b in by_person.get(a.person_id, [])}


def score_cross(left: list[Record], right: list[Record], mode: str = "multi",
                naive: bool = False) -> list[tuple[str, str, float]]:
    # Local IDs often collide across systems; only within-file uniqueness is required.
    left_by_id, right_by_id = _id_map(left, 'left'), _id_map(right, 'right')
    fn = score_pair_naive if naive else score_pair
    return [(a, b, fn(left_by_id[a], right_by_id[b]))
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
        "blocking_recall": reachable / len(truth) if truth else None,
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
    """Keep `shared` of the original unique people in both files; split
    the rest evenly so each file holds people the other has never seen.
    Shared fraction is relative to the union, not the size of either retained file.

    FEBRL4 has every person in both files; the one-to-one constraint is
    consistent with its ground truth, though greedy assignment can still err. Two real systems share some of
    their people, not all of them. Here the unshared records are still in
    the files, with no true partner, and any link they get is wrong.
    """
    import random
    if not 0 <= shared <= 1:
        raise ValueError("shared must be a fraction from 0 to 1")
    true_cross_pairs(left, right)
    lp, rp = {r.person_id for r in left}, {r.person_id for r in right}
    if lp != rp or len(lp) != len(left) or len(rp) != len(right):
        raise ValueError("partial_overlap needs fully overlapping, deduplicated benchmark files")
    people = sorted(lp)
    rng = random.Random(seed)
    rng.shuffle(people)
    n_shared = round(len(people) * shared)
    both = set(people[:n_shared])
    rest = people[n_shared:]
    only_left = set(rest[: len(rest) // 2])
    only_right = set(rest[len(rest) // 2:])
    return ([r for r in left if r.person_id in both | only_left],
            [r for r in right if r.person_id in both | only_right])
