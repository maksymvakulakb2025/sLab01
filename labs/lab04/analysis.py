"""Перевірка відповіді NVD і застосування правила варіанта."""

import math
from typing import Any, NoReturn

RULES: dict[int, dict[str, Any]] = {
    1: {"threshold": 7.0, "field": "attackVector", "expected": "NETWORK"},
    2: {"threshold": 8.0, "field": "attackComplexity", "expected": "LOW"},
    3: {"threshold": 7.0, "field": "privilegesRequired", "expected": "NONE"},
    4: {"threshold": 8.0, "field": "userInteraction", "expected": "NONE"},
    5: {"threshold": 7.0, "field": "confidentialityImpact", "expected": "HIGH"},
    6: {"threshold": 7.0, "field": "integrityImpact", "expected": "HIGH"},
    7: {"threshold": 7.0, "field": "availabilityImpact", "expected": "HIGH"},
    8: {"threshold": 9.0, "field": "scope", "expected": "CHANGED"},
    9: {"threshold": 5.0, "field": "attackVector", "expected": "LOCAL"},
    10: {"threshold": 6.0, "field": "privilegesRequired", "expected": "LOW"},
    11: {"threshold": 6.0, "field": "userInteraction", "expected": "REQUIRED"},
    12: {"threshold": 6.0, "field": "confidentialityImpact", "expected": "LOW"},
    13: {"threshold": 6.0, "field": "integrityImpact", "expected": "LOW"},
    14: {"threshold": 6.0, "field": "availabilityImpact", "expected": "LOW"},
    15: {"threshold": 8.0, "field": "attackComplexity", "expected": "HIGH"},
}

ALLOWED_VALUES: dict[str, set[str]] = {
    "attackVector": {"NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL"},
    "attackComplexity": {"LOW", "HIGH"},
    "privilegesRequired": {"NONE", "LOW", "HIGH"},
    "userInteraction": {"NONE", "REQUIRED"},
    "scope": {"UNCHANGED", "CHANGED"},
    "confidentialityImpact": {"NONE", "LOW", "HIGH"},
    "integrityImpact": {"NONE", "LOW", "HIGH"},
    "availabilityImpact": {"NONE", "LOW", "HIGH"},
}


def _invalid(message: str) -> NoReturn:
    """Викликати ValueError з повідомленням про некоректні дані."""
    raise ValueError(message)


def _optional_text(container: dict[str, Any], key: str, name: str) -> str | None:
    """Повернути непорожній рядок або None, якщо ключа немає."""
    if key not in container:
        return None
    value = container[key]
    if not isinstance(value, str) or not value.strip():
        _invalid(f"{name} має бути непорожнім рядком")
    return value


def _english_description(cve: dict[str, Any]) -> str | None:
    """Вибрати перший непорожній англійський опис або None."""
    if "descriptions" not in cve:
        return None
    descriptions = cve["descriptions"]
    if not isinstance(descriptions, list):
        _invalid("descriptions має бути списком")
    chosen = None
    for item in descriptions:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("lang"), str)
            or not isinstance(item.get("value"), str)
        ):
            _invalid("Елемент descriptions має містити рядки lang і value")
        if chosen is None and item["lang"] == "en" and item["value"].strip():
            chosen = item["value"]
    return chosen


def _select_metric(cve: dict[str, Any]) -> dict[str, Any] | None:
    """Вибрати оцінку CVSS v3.1: перша Primary, інакше перша в списку."""
    if "metrics" not in cve:
        return None
    metrics = cve["metrics"]
    if not isinstance(metrics, dict):
        _invalid("metrics має бути словником")
    if "cvssMetricV31" not in metrics:
        return None
    items = metrics["cvssMetricV31"]
    if not isinstance(items, list):
        _invalid("cvssMetricV31 має бути списком")
    if not items:
        return None
    if not all(isinstance(item, dict) for item in items):
        _invalid("Елементи cvssMetricV31 мають бути словниками")
    for item in items:
        if item.get("type") == "Primary":
            return item
    return items[0]


def _parse_score(data: dict[str, Any]) -> float:
    """Перевірити baseScore: скінченне число від 0 до 10, не bool."""
    score = data.get("baseScore")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        _invalid("baseScore має бути числом")
    if not math.isfinite(score) or not 0 <= score <= 10:
        _invalid("baseScore має бути скінченним числом від 0 до 10")
    return score


def _parse_cvss(metric: dict[str, Any]) -> dict[str, Any]:
    """Перевірити вибрану оцінку й повернути потрібні поля."""
    data = metric.get("cvssData")
    if not isinstance(data, dict):
        _invalid("cvssData має бути словником")
    score = _parse_score(data)
    version = _optional_text(data, "version", "version")
    if version is not None and version != "3.1":
        _invalid("version має дорівнювати 3.1")
    return {
        "version": version,
        "score": score,
        "source": _optional_text(metric, "source", "source"),
        "vector": _optional_text(data, "vectorString", "vectorString"),
        "data": data,
    }


def extract_record(payload: Any, cve_id: str) -> dict[str, Any] | None:
    """Перевірити відповідь NVD і повернути внутрішній запис або None.

    Запис — словник з ключами: description (str | None),
    vuln_status (str | None) і cvss. Ключ cvss дорівнює None, якщо оцінки
    немає або її не аналізують (статус Rejected чи відсутній статус).
    Інакше cvss — словник: version, score, source, vector та data
    (повний cvssData вибраної оцінки).
    Некоректна структура відповіді викликає ValueError.
    """
    if not isinstance(payload, dict) or not isinstance(
        payload.get("vulnerabilities"), list
    ):
        _invalid("Відповідь має містити список vulnerabilities")
    items = payload["vulnerabilities"]
    if not items:
        return None
    if len(items) > 1:
        _invalid("Очікується не більше одного елемента vulnerabilities")
    item = items[0]
    cve = item.get("cve") if isinstance(item, dict) else None
    if not isinstance(cve, dict):
        _invalid("Елемент має містити словник cve")
    if cve.get("id") != cve_id:
        _invalid("Ідентифікатор у відповіді не збігається із запитаним")
    status = _optional_text(cve, "vulnStatus", "vulnStatus")
    record: dict[str, Any] = {
        "description": _english_description(cve),
        "vuln_status": status,
        "cvss": None,
    }
    if status is None or status == "Rejected":
        return record
    metric = _select_metric(cve)
    if metric is not None:
        record["cvss"] = _parse_cvss(metric)
    return record


def build_report(
    record: dict[str, Any] | None, cve_id: str, variant: int
) -> dict[str, Any]:
    """Застосувати правило варіанта й повернути словник звіту."""
    if isinstance(variant, bool) or variant not in RULES:
        _invalid("Некоректний номер варіанта")
    rule = dict(RULES[variant])
    report: dict[str, Any] = {
        "cve_id": cve_id,
        "variant": variant,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": rule,
        "observed": None,
        "decision": "not_found",
    }
    if record is None:
        return report
    report["description"] = record["description"]
    report["vuln_status"] = record["vuln_status"]
    if record["vuln_status"] == "Rejected":
        report["decision"] = "rejected"
        return report
    cvss = record["cvss"]
    if record["vuln_status"] is None or cvss is None:
        report["decision"] = "insufficient_data"
        return report
    report["cvss_version"] = cvss["version"]
    report["score"] = cvss["score"]
    report["score_source"] = cvss["source"]
    report["vector"] = cvss["vector"]
    if rule["field"] not in cvss["data"]:
        report["decision"] = "insufficient_data"
        return report
    observed = cvss["data"][rule["field"]]
    if observed not in ALLOWED_VALUES[rule["field"]]:
        _invalid(f"Недопустиме значення поля {rule['field']}")
    report["observed"] = observed
    if cvss["score"] >= rule["threshold"] and observed == rule["expected"]:
        report["decision"] = "review"
    else:
        report["decision"] = "other"
    return report
