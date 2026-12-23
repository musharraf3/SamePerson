"""Two-system linkage: cross-file candidates and the one-to-one constraint."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sameperson.generate import Record
from sameperson.linkage import (
    cross_candidates,
    evaluate,
    one_to_one,
    partial_overlap,
    sweep_links,
    true_cross_pairs,
)

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "data", "febrl")
needs_febrl4 = pytest.mark.skipif(
    not os.path.exists(os.path.join(DATA, "dataset4b.csv")),
    reason="run scripts/fetch_data.py first")


def _rec(rid, pid, surname="smith", dob="1950-01-01"):
    return Record(record_id=rid, person_id=pid, given="ann", surname=surname,
                  dob=dob, sex="", address="", city="", state="", postal="",
                  phone="")


def test_only_cross_file_pairs_are_candidates():
    left = [_rec("a1", "p1"), _rec("a2", "p2")]
    right = [_rec("b1", "p1"), _rec("b2", "p2")]
    pairs = cross_candidates(left, right)
    assert pairs == {("a1", "b1"), ("a1", "b2"), ("a2", "b1"), ("a2", "b2")}
    assert ("a1", "a2") not in pairs and ("b1", "b2") not in pairs


def test_one_to_one_keeps_the_best_link_per_record():
    scored = [("a1", "b1", 0.9), ("a1", "b2", 0.8), ("a2", "b2", 0.85),
              ("a2", "b1", 0.95)]
    assert sorted(one_to_one(scored)) == [("a1", "b2", 0.8), ("a2", "b1", 0.95)]


def test_one_to_one_does_not_depend_on_input_order():
    scored = [("a1", "b1", 0.9), ("a2", "b1", 0.9), ("a2", "b2", 0.7)]
    assert one_to_one(scored) == one_to_one(list(reversed(scored)))


def test_a_record_with_no_partner_is_linked_wrongly_under_one_to_one():
    # a2's person is not in file B, b2's person is not in file A. With every
    # record used once, the leftover pair is linked anyway if it clears the
    # threshold: the cost of the constraint when files only partly overlap.
    scored = [("a1", "b1", 0.95), ("a2", "b2", 0.6)]
    truth = {("a1", "b1")}
    row = sweep_links(one_to_one(scored), truth, [0.5])[0]
    assert row == {"threshold": 0.5, "over_merge": 1, "under_merge": 0}


def test_under_merge_counts_pairs_never_scored():
    truth = {("a1", "b1"), ("a2", "b2")}
    row = sweep_links([("a1", "b1", 0.9)], truth, [0.5])[0]
    assert row["under_merge"] == 1 and row["over_merge"] == 0


def test_partial_overlap_leaves_unshared_people_on_each_side():
    left = [_rec(f"a{i}", f"p{i}") for i in range(10)]
    right = [_rec(f"b{i}", f"p{i}") for i in range(10)]
    lo, ro = partial_overlap(left, right, 0.4, seed=1)
    shared = {r.person_id for r in lo} & {r.person_id for r in ro}
    assert len(shared) == 4
    assert len(lo) == 7 and len(ro) == 7
    assert len(true_cross_pairs(lo, ro)) == 4


@needs_febrl4
def test_febrl4_full_overlap_hides_what_one_to_one_costs_at_partial_overlap():
    from sameperson.datasets import load_febrl4
    thresholds = [round(0.30 + 0.02 * i, 2) for i in range(35)]
    left, right = load_febrl4()
    full = evaluate(left, right, thresholds)
    assert full["true_pairs"] == 5000
    op = full["one_to_one"]["operating_points"]["50"]
    assert (op["over_merge"], op["under_merge"]) == (0, 11)
    lo, ro = partial_overlap(left, right, 0.5)
    from sameperson.linkage import score_cross
    row = sweep_links(one_to_one(score_cross(lo, ro)),
                      true_cross_pairs(lo, ro), [op["threshold"]])[0]
    assert row["over_merge"] == 138



def test_local_record_ids_can_overlap_between_systems():
    from sameperson.linkage import score_cross
    from sameperson.score import score_pair

    a = _rec("001", "p1")
    b = _rec("001", "p2", surname="jones")
    assert score_cross([a], [b]) == [("001", "001", score_pair(a, b))]
    assert score_pair(a, b) < score_pair(b, b)


def test_duplicate_record_ids_inside_either_file_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        cross_candidates([_rec("001", "p1"), _rec("001", "p2")], [_rec("001", "p3")])
    with pytest.raises(ValueError, match="unique"):
        cross_candidates([_rec("001", "p3")], [_rec("001", "p1"), _rec("001", "p2")])


def test_unknown_truth_does_not_produce_cross_file_error_rates():
    a = _rec("a1", "p1")
    a.truth_known = False
    with pytest.raises(ValueError, match="complete person ground truth"):
        evaluate([a], [_rec("b1", "p1")], [0.5])
    report = evaluate([_rec("a1", "p1")], [_rec("b1", "p2")], [0.5])
    assert report["true_pairs"] == 0 and report["blocking_recall"] is None


def test_partial_overlap_requires_a_full_adjudicated_overlap():
    with pytest.raises(ValueError, match="fully overlapping"):
        partial_overlap([_rec("a1", "p1")], [_rec("b1", "p2")], 0.5)
    with pytest.raises(ValueError, match="fraction"):
        partial_overlap([_rec("a1", "p1")], [_rec("b1", "p1")], 1.1)
