"""Тести перевірки відповіді NVD і правила варіанта 5."""

import copy
import json
from pathlib import Path

import pytest

from labs.lab04 import analysis

CVE_ID = "CVE-2099-10001"
VARIANT = 5
SAMPLE_PATH = Path(__file__).resolve().parents[1] / "data" / "nvd_sample.json"


@pytest.fixture
def payload():
    """Нова копія синтетичної відповіді для кожного тесту."""
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def cve_of(payload):
    return payload["vulnerabilities"][0]["cve"]


def metric_of(payload):
    return cve_of(payload)["metrics"]["cvssMetricV31"][0]


def data_of(payload):
    return metric_of(payload)["cvssData"]


def decide(payload):
    record = analysis.extract_record(payload, CVE_ID)
    return analysis.build_report(record, CVE_ID, VARIANT)


@pytest.mark.parametrize(
    ("score", "impact", "expected"),
    [
        (6.9, "HIGH", "other"),
        (7.0, "HIGH", "review"),
        (7.1, "HIGH", "review"),
        (9.8, "LOW", "other"),
        (9.8, "NONE", "other"),
        (7.0, "LOW", "other"),
        (0, "HIGH", "other"),
        (10, "HIGH", "review"),
    ],
)
def test_decision_for_score_and_impact(payload, score, impact, expected):
    data_of(payload)["baseScore"] = score
    data_of(payload)["confidentialityImpact"] = impact
    assert decide(payload)["decision"] == expected


def test_sample_gives_full_report(payload):
    assert decide(payload) == {
        "cve_id": CVE_ID,
        "variant": 5,
        "description": "Synthetic vulnerability for offline API testing.",
        "vuln_status": "Analyzed",
        "cvss_version": "3.1",
        "score": 9.8,
        "score_source": "nvd@nist.gov",
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "rule": {
            "threshold": 7.0,
            "field": "confidentialityImpact",
            "expected": "HIGH",
        },
        "observed": "HIGH",
        "decision": "review",
    }


def test_extract_does_not_change_payload(payload):
    before = copy.deepcopy(payload)
    analysis.extract_record(payload, CVE_ID)
    assert payload == before


def test_not_found():
    report = analysis.build_report(
        analysis.extract_record({"vulnerabilities": []}, CVE_ID), CVE_ID, VARIANT
    )
    assert report["decision"] == "not_found"
    assert report["cve_id"] == CVE_ID
    assert report["variant"] == 5
    assert report["rule"]["field"] == "confidentialityImpact"
    for key in (
        "description",
        "vuln_status",
        "cvss_version",
        "score",
        "score_source",
        "vector",
        "observed",
    ):
        assert report[key] is None


def test_rejected_even_with_high_score(payload):
    cve_of(payload)["vulnStatus"] = "Rejected"
    report = decide(payload)
    assert report["decision"] == "rejected"
    assert report["vuln_status"] == "Rejected"
    assert report["description"] == "Synthetic vulnerability for offline API testing."
    assert report["score"] is None
    assert report["observed"] is None


def test_rejected_ignores_broken_metrics(payload):
    cve_of(payload)["vulnStatus"] = "Rejected"
    cve_of(payload)["metrics"] = None
    assert decide(payload)["decision"] == "rejected"


def test_missing_status_is_insufficient_data(payload):
    del cve_of(payload)["vulnStatus"]
    report = decide(payload)
    assert report["decision"] == "insufficient_data"
    assert report["vuln_status"] is None
    assert report["score"] is None
    assert report["observed"] is None


@pytest.mark.parametrize("change", ["no_metrics", "no_v31", "empty_list"])
def test_missing_score_is_insufficient_data(payload, change):
    cve = cve_of(payload)
    if change == "no_metrics":
        del cve["metrics"]
    elif change == "no_v31":
        cve["metrics"] = {}
    else:
        cve["metrics"]["cvssMetricV31"] = []
    report = decide(payload)
    assert report["decision"] == "insufficient_data"
    assert report["score"] is None
    assert report["observed"] is None


def test_missing_rule_field_is_insufficient_data(payload):
    del data_of(payload)["confidentialityImpact"]
    report = decide(payload)
    assert report["decision"] == "insufficient_data"
    assert report["observed"] is None


@pytest.mark.parametrize("value", [None, "MAYBE", "high", 1])
def test_invalid_rule_field_raises(payload, value):
    data_of(payload)["confidentialityImpact"] = value
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize(
    "score", ["9.8", True, False, None, float("nan"), float("inf"), -0.1, 10.1, 11]
)
def test_invalid_score_raises(payload, score):
    data_of(payload)["baseScore"] = score
    with pytest.raises(ValueError):
        decide(payload)


def test_missing_score_value_raises(payload):
    del data_of(payload)["baseScore"]
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize("bad", [None, [], "text", 5])
def test_invalid_metrics_structure_raises(payload, bad):
    cve_of(payload)["metrics"] = bad
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize("bad", [None, {}, "text"])
def test_invalid_metric_list_raises(payload, bad):
    cve_of(payload)["metrics"]["cvssMetricV31"] = bad
    with pytest.raises(ValueError):
        decide(payload)


def test_metric_item_must_be_dict(payload):
    cve_of(payload)["metrics"]["cvssMetricV31"] = ["text"]
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize("bad", [None, [], "text"])
def test_cvss_data_must_be_dict(payload, bad):
    metric_of(payload)["cvssData"] = bad
    with pytest.raises(ValueError):
        decide(payload)


def test_wrong_cvss_version_raises(payload):
    data_of(payload)["version"] = "3.0"
    with pytest.raises(ValueError):
        decide(payload)


def test_missing_optional_report_fields_are_none(payload):
    del data_of(payload)["version"]
    del data_of(payload)["vectorString"]
    del metric_of(payload)["source"]
    report = decide(payload)
    assert report["cvss_version"] is None
    assert report["vector"] is None
    assert report["score_source"] is None
    assert report["decision"] == "review"


@pytest.mark.parametrize("key", ["vectorString", "version"])
def test_empty_optional_text_raises(payload, key):
    data_of(payload)[key] = "  "
    with pytest.raises(ValueError):
        decide(payload)


def test_empty_source_raises(payload):
    metric_of(payload)["source"] = ""
    with pytest.raises(ValueError):
        decide(payload)


def test_primary_wins_over_previous_secondary(payload):
    secondary = copy.deepcopy(metric_of(payload))
    secondary["type"] = "Secondary"
    secondary["source"] = "other@example.invalid"
    secondary["cvssData"]["baseScore"] = 3.0
    secondary["cvssData"]["confidentialityImpact"] = "LOW"
    cve_of(payload)["metrics"]["cvssMetricV31"].insert(0, secondary)
    report = decide(payload)
    assert report["score"] == 9.8
    assert report["score_source"] == "nvd@nist.gov"
    assert report["decision"] == "review"


def test_first_metric_used_without_primary(payload):
    metric_of(payload)["type"] = "Secondary"
    second = copy.deepcopy(metric_of(payload))
    second["cvssData"]["baseScore"] = 1.0
    cve_of(payload)["metrics"]["cvssMetricV31"].append(second)
    report = decide(payload)
    assert report["score"] == 9.8
    assert report["decision"] == "review"


def test_description_first_non_empty_english(payload):
    cve_of(payload)["descriptions"] = [
        {"lang": "es", "value": "Descripción"},
        {"lang": "en", "value": "  "},
        {"lang": "en", "value": "First English"},
        {"lang": "en", "value": "Second English"},
    ]
    assert decide(payload)["description"] == "First English"


def test_description_missing_or_without_english_is_none(payload):
    cve_of(payload)["descriptions"] = [{"lang": "es", "value": "Descripción"}]
    assert decide(payload)["description"] is None
    del cve_of(payload)["descriptions"]
    assert decide(payload)["description"] is None


@pytest.mark.parametrize("bad", [None, "text", [{"lang": "en"}], ["text"]])
def test_invalid_descriptions_raise(payload, bad):
    cve_of(payload)["descriptions"] = bad
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize("bad", [None, [], "text", {"vulnerabilities": None}])
def test_invalid_payload_raises(bad):
    with pytest.raises(ValueError):
        analysis.extract_record(bad, CVE_ID)


def test_two_vulnerabilities_raise(payload):
    payload["vulnerabilities"].append(copy.deepcopy(payload["vulnerabilities"][0]))
    with pytest.raises(ValueError):
        decide(payload)


def test_other_cve_id_raises(payload):
    cve_of(payload)["id"] = "CVE-2099-99999"
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize("bad", [None, "", 5])
def test_invalid_status_value_raises(payload, bad):
    cve_of(payload)["vulnStatus"] = bad
    with pytest.raises(ValueError):
        decide(payload)


@pytest.mark.parametrize("variant", [0, 16, -1, True, "5", None])
def test_invalid_variant_raises(variant):
    with pytest.raises(ValueError):
        analysis.build_report(None, CVE_ID, variant)


def test_rule_of_variant_five():
    report = analysis.build_report(None, CVE_ID, 5)
    assert report["rule"] == {
        "threshold": 7.0,
        "field": "confidentialityImpact",
        "expected": "HIGH",
    }


def test_other_variant_uses_its_own_rule(payload):
    record = analysis.extract_record(payload, CVE_ID)
    report = analysis.build_report(record, CVE_ID, 1)
    assert report["rule"]["field"] == "attackVector"
    assert report["observed"] == "NETWORK"
    assert report["decision"] == "review"
