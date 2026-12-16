"""The output contract rejects reports that are internally inconsistent."""
import pytest
from pydantic import ValidationError

from mh_report import Report, generate_report


def sample() -> dict:
    return generate_report({"assessment_id": "t", "age": 21,
                            "phq9": {"items": [2] * 8 + [0]}}).model_dump()


def test_report_survives_json_round_trip():
    report = Report.model_validate(sample())
    assert Report.model_validate_json(report.model_dump_json()) == report


@pytest.mark.parametrize("corrupt", [
    lambda r: r["results"][0].update(score=99),
    lambda r: r["results"][0].update(score=3),
    lambda r: r["results"][0]["explanation"][0].update(sources=["invented2099"]),
    lambda r: r.update(references=[]),
    lambda r: r.update(diagnosis="anything"),
    lambda r: r.pop("safety"),
    lambda r: r.pop("disclaimer"),
], ids=["score-range", "score-sum", "invented-citation", "missing-reference",
        "extra-field", "no-safety", "no-disclaimer"])
def test_inconsistent_report_rejected(corrupt):
    data = sample()
    corrupt(data)
    with pytest.raises(ValidationError):
        Report.model_validate(data)
