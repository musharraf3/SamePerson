"""Bring-your-own-data paths: CSV and FHIR readers, and what the command line
says when the input carries no ground truth."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sameperson.adapter import from_csv, from_fhir_bundle, has_ground_truth  # noqa: E402
from sameperson.cli import main  # noqa: E402

HEADER = "id,first,last,dob,zip,{truth}\n"
ROWS = [
    ("r1", "Robert", "Smith", "19700304", "97301", "P1"),
    ("r2", "Bob", "Smith", "1970-03-04", "97301", "P1"),
    ("r3", "Maria", "Lopez", "19851111", "97302", "P2"),
    ("r4", "Mariah", "Lopez", "1985-11-11", "97302", "P2"),
    ("r5", "Ann", "Ng", "19900101", "97303", "P3"),
]


def _csv(tmp_path, truth="adjudicated_id", with_truth=True):
    path = tmp_path / "records.csv"
    lines = [HEADER.format(truth=truth if with_truth else "note")]
    lines += [",".join(r[:5] + ((r[5],) if with_truth else ("",))) + "\n" for r in ROWS]
    path.write_text("".join(lines))
    return str(path)


def test_compact_dates_become_iso(tmp_path):
    recs = from_csv(_csv(tmp_path))
    assert {r.dob for r in recs} == {"1970-03-04", "1985-11-11", "1990-01-01"}


def test_without_a_truth_column_every_record_is_its_own_person(tmp_path):
    recs = from_csv(_csv(tmp_path, with_truth=False))
    assert [r.person_id for r in recs] == ["r1", "r2", "r3", "r4", "r5"]
    assert not has_ground_truth(recs)


def test_truth_column_can_be_named(tmp_path):
    recs = from_csv(_csv(tmp_path), truth_column="adjudicated_id")
    assert [r.person_id for r in recs] == ["P1", "P1", "P2", "P2", "P3"]
    assert has_ground_truth(recs)


def test_default_truth_column_is_still_found(tmp_path):
    recs = from_csv(_csv(tmp_path, truth="truth_id"))
    assert has_ground_truth(recs)


def test_no_truth_means_no_error_counts(tmp_path, capsys):
    # Before: the report printed "over-merges N (people who could be handed
    # another person's record)" for every genuine duplicate it found.
    assert main(["--csv", _csv(tmp_path, with_truth=False)]) == 0
    out = capsys.readouterr().out
    assert "No ground truth" in out
    assert "operating point" in out
    assert "over-merges    " not in out
    assert "threshold      " not in out
    assert "pairs the matcher would link" in out


def test_no_truth_json_says_so(tmp_path, capsys):
    assert main(["--csv", _csv(tmp_path, with_truth=False), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ground_truth"] is False
    assert "operating_point" not in report


def test_with_truth_the_full_report_runs(tmp_path, capsys):
    assert main(["--csv", _csv(tmp_path), "--truth", "adjudicated_id", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["blocking"]["true_pairs"] == 2
    assert "operating_point" in report


def _bundle(tmp_path, patients):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps({"resourceType": "Bundle",
                                "entry": [{"resource": p} for p in patients]}))
    return str(path)


def _patient(pid, family, given, old=None, link=None):
    names = [{"use": "official", "family": family, "given": [given]}]
    if old:
        names.append({"use": "old", "family": old, "given": [given]})
    p = {"resourceType": "Patient", "id": pid, "name": names, "birthDate": "1980-02-03",
         "gender": "female"}
    if link:
        p["link"] = [{"other": {"reference": f"Patient/{link}"}, "type": "seealso"}]
    return p


def test_fhir_old_name_is_its_own_record_for_the_same_person(tmp_path):
    recs = from_fhir_bundle(_bundle(tmp_path, [_patient("a", "Khan", "Sara", old="Ali")]))
    assert [(r.record_id, r.surname, r.person_id) for r in recs] == \
        [("a#0", "Khan", "a"), ("a#1", "Ali", "a")]
    assert recs[1].conditions == ["name_use:old"]


def test_fhir_patient_link_preserves_source_relationship(tmp_path):
    # The source assertion remains available as a positive relationship;
    # neither it nor absent links establish a complete ground-truth partition.
    recs = from_fhir_bundle(_bundle(tmp_path, [
        _patient("a", "Khan", "Sara"), _patient("b", "Khan", "Sarah", link="a"),
        _patient("c", "Diaz", "Leo")]))
    people = {r.record_id: r.person_id for r in recs}
    assert people["a#0"] == people["b#0"]
    assert people["c#0"] != people["a#0"]


def test_fhir_non_patient_entries_are_skipped(tmp_path):
    recs = from_fhir_bundle(_bundle(tmp_path, [
        {"resourceType": "Observation", "id": "o1"}, _patient("a", "Khan", "Sara")]))
    assert [r.record_id for r in recs] == ["a#0"]


def test_truth_flag_needs_csv(capsys):
    try:
        main(["--truth", "x"])
    except SystemExit as e:
        assert e.code == 2
    else:
        raise AssertionError("expected a usage error")

def test_partial_truth_does_not_turn_missing_labels_into_negative_pairs(tmp_path, capsys):
    path = tmp_path / "partial.csv"
    path.write_text("id,first,last,dob,truth_id\n"
                    "a,Ana,Lee,1970-03-04,P1\n"
                    "b,Ana,Lee,1970-03-04,P1\n"
                    "c,Maria,Lopez,1985-11-11,\n"
                    "d,Maria,Lopez,1985-11-11,\n")
    assert main(["--csv", str(path), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ground_truth"] is False
    assert "operating_point" not in report


def test_fully_adjudicated_singletons_are_valid(tmp_path, capsys):
    path = tmp_path / "singleton.csv"
    path.write_text("id,first,last,dob,truth_id\n"
                    "a,Ana,Lee,1970-03-04,P1\n"
                    "b,Ana,Lee,1970-03-04,P2\n")
    assert main(["--csv", str(path), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ground_truth"] is True
    assert report["blocking"]["true_pairs"] == 0
    assert report["blocking"]["blocking_recall"] is None
    assert report["operating_point"]["over_merge"] == 1


def test_fhir_positive_links_are_not_complete_adjudication(tmp_path, capsys):
    path = _bundle(tmp_path, [_patient("a", "Khan", "Sara", old="Ali"),
                             _patient("b", "Khan", "Sara")])
    assert main(["--fhir", path, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ground_truth"] is False
    assert "operating_point" not in report


def test_duplicate_record_id_rejected(tmp_path, capsys):
    path = tmp_path / "duplicate_id.csv"
    path.write_text("id,first,last,dob,truth_id\n"
                    "a,Ana,Lee,1970-03-04,P1\n"
                    "a,Maria,Lopez,1985-11-11,P2\n")
    assert main(["--csv", str(path), "--json"]) == 2
    assert "unique" in capsys.readouterr().err

def test_fhir_external_link_does_not_join_local_patient_id(tmp_path):
    a = _patient("a", "Khan", "Sara")
    a["link"] = [{"other": {"reference": "RelatedPerson/b"}, "type": "seealso"},
                 {"other": {"reference": "https://example.invalid/fhir/Patient/b"},
                  "type": "seealso"}]
    records = from_fhir_bundle(_bundle(tmp_path, [a, _patient("b", "Diaz", "Leo")]))
    assert records[0].person_id != records[1].person_id
    assert not has_ground_truth(records)
