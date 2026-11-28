import json

import pytest

from ingest.web.reports import list_reports, read_report

SAMPLE_REPORT = {
    "dataset": "synth",
    "generated": True,
    "cases": [],
    "summary": {
        "statuses": {"verified": 1, "unverified": 0, "low_confidence": 0},
        "verified_but_wrong": 0.0,
        "cases": 1,
        "errors": 0,
        "model_errors": 0,
        "cell_accuracy": 1.0,
        "number_recall": 1.0,
        "seconds_per_page": 1.2,
    },
}


def test_reports_lists_only_evaluation_reports(tmp_path):
    (tmp_path / "good.json").write_text(json.dumps(SAMPLE_REPORT), encoding="utf-8")
    (tmp_path / "other.json").write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not valid json", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("hi", encoding="utf-8")

    listed = list_reports(tmp_path)
    assert [r["name"] for r in listed] == ["good.json"]
    assert listed[0]["modified"]
    assert read_report(tmp_path, "good.json")["dataset"] == "synth"


@pytest.mark.parametrize("name", ["../secret.json", "nope.json", "C:/x.json", "other.json", "broken.json"])
def test_report_name_outside_the_list_is_refused(tmp_path, name):
    (tmp_path / "good.json").write_text(json.dumps(SAMPLE_REPORT), encoding="utf-8")
    (tmp_path / "other.json").write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{bad", encoding="utf-8")
    with pytest.raises(KeyError):
        read_report(tmp_path, name)
