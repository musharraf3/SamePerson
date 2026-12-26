"""Merged charts: what the pairwise decisions do once they are applied."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sameperson.cluster import (  # noqa: E402
    chart_errors, chart_sweep, guarded_chart_errors, guarded_merge, merge)
from sameperson.generate import Record, build  # noqa: E402
from sameperson.harm import by_condition, label_pairs  # noqa: E402
from sameperson.score import score_all  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "data", "febrl")
needs_febrl = pytest.mark.skipif(not os.path.exists(os.path.join(DATA, "dataset3.csv")),
                                 reason="run scripts/fetch_data.py first")


def _recs(*pairs):
    return [Record(record_id=r, person_id=p, given="", surname="", dob="", sex="",
                   address="", city="", state="", postal="", phone="")
            for r, p in pairs]


def test_a_chain_merges_records_that_were_never_compared():
    charts = merge(["a", "b", "c", "d"], [("a", "b", 0.9), ("b", "c", 0.9)], 0.8)
    assert charts == [["a", "b", "c"], ["d"]]


def test_links_below_the_threshold_do_not_merge():
    assert merge(["a", "b"], [("a", "b", 0.5)], 0.8) == [["a"], ["b"]]


def test_one_wrong_link_pulls_in_the_whole_second_person():
    # p1 has records a, b; p2 has c, d. One wrong link b-c joins all four:
    # pairwise that is 1 over-merge, in the merged chart it is 4 record pairs
    # (a-c, a-d, b-c, b-d) and 2 people sharing a chart.
    recs = _recs(("a", "p1"), ("b", "p1"), ("c", "p2"), ("d", "p2"))
    scored = [("a", "b", 0.9), ("c", "d", 0.9), ("b", "c", 0.85)]
    e = chart_errors(recs, scored, 0.8)
    assert e["over_merge"] == 4
    assert e["under_merge"] == 0
    assert (e["mixed_charts"], e["people_in_mixed_charts"], e["records_in_mixed_charts"]) \
        == (1, 2, 4)
    assert e["largest_chart"] == 4


def test_a_chain_recovers_a_pair_blocking_never_scored():
    # a-c was never a candidate pair; a-b and b-c link it anyway.
    recs = _recs(("a", "p1"), ("b", "p1"), ("c", "p1"))
    e = chart_errors(recs, [("a", "b", 0.9), ("b", "c", 0.9)], 0.8)
    assert e["under_merge"] == 0
    assert e["over_merge"] == 0


def test_nothing_linked_means_every_true_pair_is_an_under_merge():
    recs = _recs(("a", "p1"), ("b", "p1"), ("c", "p1"), ("d", "p2"))
    e = chart_errors(recs, [], 0.8)
    assert (e["over_merge"], e["under_merge"], e["largest_chart"]) == (0, 3, 1)


def test_sweep_matches_merging_from_scratch_at_every_threshold():
    recs = build(300, 0.5)
    scored = score_all(recs, "multi")
    thresholds = [round(0.40 + 0.04 * i, 2) for i in range(15)]
    assert chart_sweep(recs, scored, thresholds) == \
        [chart_errors(recs, scored, t) for t in thresholds]


def test_merged_over_merges_never_fall_below_pairwise():
    recs = build(300, 0.5)
    scored = score_all(recs, "multi")
    labelled = label_pairs(recs, scored)
    for t in (0.5, 0.6, 0.7, 0.8):
        pairwise = sum(1 for _a, _b, s, same in labelled if s >= t and not same)
        assert chart_errors(recs, scored, t)["over_merge"] >= pairwise


def test_condition_ties_have_a_fixed_order():
    # Ties used to come out in set order, so results.json changed from run to
    # run with no change in any number.
    recs = _recs(("a", "p1"), ("b", "p1"), ("c", "p2"), ("d", "p2"))
    recs[1].conditions = ["zeta_changed"]
    recs[3].conditions = ["alpha_changed"]
    cond = by_condition([("a", "b", 0.5, True), ("c", "d", 0.5, True)], recs, 0.8)
    assert list(cond) == ["alpha_changed", "zeta_changed"]


@needs_febrl
def test_febrl3_symmetric_threshold_once_charts_merge():
    from sameperson.datasets import load_febrl
    recs = load_febrl("febrl3")
    scored = score_all(recs, "multi")
    e = chart_errors(recs, scored, 0.62)
    # Pairwise at 0.62: 10 over-merges, 143 under-merges (README table).
    assert (e["over_merge"], e["under_merge"]) == (37, 53)
    assert (e["mixed_charts"], e["people_in_mixed_charts"]) == (3, 7)

def test_one_person_in_two_mixed_charts_counts_once():
    recs = _recs(("a", "p1"), ("b", "p1"), ("c", "p2"), ("d", "p3"))
    scored = [("a", "c", 0.9), ("b", "d", 0.9), ("a", "b", 0.7)]
    thresholds = [0.95, 0.8, 0.6]
    expected = [chart_errors(recs, scored, t) for t in thresholds]
    assert expected[1]["mixed_charts"] == 2
    assert expected[1]["people_in_mixed_charts"] == 3
    assert [x["people_in_mixed_charts"] for x in expected] == [0, 3, 3]
    assert chart_sweep(recs, scored, thresholds) == expected


def _idrecs(*rows):
    return [Record(record_id=r, person_id=p, given="", surname="", dob="", sex="",
                   address="", city="", state="", postal="", phone="", identifier=i)
            for r, p, i in rows]


def test_guard_refuses_a_link_between_charts_with_different_identifiers():
    recs = _idrecs(("a", "p1", "111"), ("b", "p1", "111"),
                   ("c", "p2", "222"), ("d", "p2", "222"))
    scored = [("a", "b", 0.9), ("c", "d", 0.9), ("b", "c", 0.85)]
    charts, refused = guarded_merge(recs, scored, 0.8)
    assert charts == [["a", "b"], ["c", "d"]]
    assert refused == [("b", "c")]
    g = guarded_chart_errors(recs, scored, 0.8)
    assert g["over_merge"] == 0 and g["links_refused"] == 1
    assert g["links_refused_same_person"] == 0
    # Unguarded, the same links put two people in one chart.
    assert chart_errors(recs, scored, 0.8)["over_merge"] == 4


def test_guard_ignores_blank_identifiers():
    recs = _idrecs(("a", "p1", ""), ("b", "p2", ""), ("c", "p2", "222"))
    scored = [("a", "b", 0.9), ("b", "c", 0.85)]
    charts, refused = guarded_merge(recs, scored, 0.8)
    assert charts == [["a", "b", "c"]] and refused == []
    assert guarded_chart_errors(recs, scored, 0.8)["over_merge"] == \
        chart_errors(recs, scored, 0.8)["over_merge"]


def test_guard_cost_a_typo_in_one_copy_blocks_a_true_merge():
    recs = _idrecs(("a", "p1", "111"), ("b", "p1", "117"))
    g = guarded_chart_errors(recs, [("a", "b", 0.95)], 0.8)
    assert g["under_merge"] == 1
    assert g["links_refused"] == 1 and g["links_refused_same_person"] == 1


def test_guard_checks_the_whole_chart_not_just_the_pair():
    # c has no identifier, so c-d alone would pass, but c already sits in a
    # chart holding 111 and d holds 222.
    recs = _idrecs(("a", "p1", "111"), ("c", "p1", ""), ("d", "p2", "222"))
    scored = [("a", "c", 0.9), ("c", "d", 0.85)]
    charts, refused = guarded_merge(recs, scored, 0.8)
    assert charts == [["a", "c"], ["d"]] and refused == [("c", "d")]


def test_guarded_counts_match_unguarded_when_nothing_is_refused():
    recs = _idrecs(("a", "p1", "111"), ("b", "p1", "111"), ("c", "p2", ""))
    scored = [("a", "b", 0.9), ("a", "c", 0.7)]
    g = guarded_chart_errors(recs, scored, 0.8)
    u = chart_errors(recs, scored, 0.8)
    assert {k: g[k] for k in u if k != "threshold"} == \
        {k: u[k] for k in u if k != "threshold"}


def test_equal_score_conflict_is_held_regardless_of_order_or_orientation():
    recs = _idrecs(("a", "p1", "111"), ("b", "p1", ""),
                   ("c", "p2", "222"), ("d", "p3", "333"),
                   ("e", "p3", "333"))
    edges = [("a", "b", 0.9), ("b", "c", 0.9), ("d", "e", 0.9)]
    expected = ([["a"], ["b"], ["c"], ["d", "e"]], [("a", "b"), ("b", "c")])
    assert guarded_merge(recs, edges, 0.8) == expected
    assert guarded_merge(recs, [(b, a, s) for a, b, s in reversed(edges)], 0.8) == expected
