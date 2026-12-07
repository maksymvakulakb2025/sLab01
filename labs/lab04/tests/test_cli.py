"""Тести командного інтерфейсу: аргументи, коди завершення, виведення."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import main

CVE_ID = "CVE-2099-10001"
SAMPLE_PATH = Path(__file__).resolve().parents[1] / "data" / "nvd_sample.json"


@pytest.fixture
def payload():
    """Нова копія синтетичної відповіді для кожного тесту."""
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def no_network(monkeypatch):
    """Підмінити клієнт так, щоб будь-який мережевий виклик провалив тест."""
    fake = Mock(side_effect=AssertionError("мережевий запит заборонено"))
    monkeypatch.setattr(main.api_client, "fetch_response", fake)
    return fake


def write_json(tmp_path, data):
    path = tmp_path / "response.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_local_run_prints_one_json_report(capsys, no_network):
    code = main.main(["--cve", CVE_ID, "--input", str(SAMPLE_PATH)])

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert captured.out.count("\n") == 1
    report = json.loads(captured.out)
    assert report["cve_id"] == CVE_ID
    assert report["variant"] == 5
    assert report["score"] == 9.8
    assert report["observed"] == "HIGH"
    assert report["decision"] == "review"
    no_network.assert_not_called()


def test_output_keeps_unicode(capsys, no_network, payload, tmp_path):
    payload["vulnerabilities"][0]["cve"]["descriptions"][0]["value"] = "Опис помилки"
    path = write_json(tmp_path, payload)

    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Опис помилки" in out
    assert "\\u" not in out


@pytest.mark.parametrize(
    ("change", "decision"),
    [
        ("not_found", "not_found"),
        ("rejected", "rejected"),
        ("no_status", "insufficient_data"),
    ],
)
def test_non_error_states_exit_with_zero(
    capsys, no_network, payload, tmp_path, change, decision
):
    cve = payload["vulnerabilities"][0]["cve"]
    if change == "not_found":
        payload["vulnerabilities"] = []
    elif change == "rejected":
        cve["vulnStatus"] = "Rejected"
    else:
        del cve["vulnStatus"]
    path = write_json(tmp_path, payload)

    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["decision"] == decision
    assert captured.err == ""


def test_missing_input_file(capsys, no_network, tmp_path):
    missing = tmp_path / "missing.json"

    assert main.main(["--cve", CVE_ID, "--input", str(missing)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Помилка" in captured.err
    assert "Traceback" not in captured.err


def test_invalid_json_file(capsys, no_network, tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")

    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "JSON" in captured.err


def test_input_file_not_utf8(capsys, no_network, tmp_path):
    path = tmp_path / "latin.json"
    path.write_bytes(b'{"x": "\xff\xfe"}')

    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "UTF-8" in captured.err


def test_invalid_structure_in_file(capsys, no_network, tmp_path):
    path = write_json(tmp_path, {"vulnerabilities": "text"})

    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Помилка" in captured.err


def test_other_cve_in_file_is_error(capsys, no_network):
    assert main.main(["--cve", "CVE-2099-10002", "--input", str(SAMPLE_PATH)]) == 1
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "bad_cve",
    ["cve-2021-44228", "CVE-21-44228", "CVE-2021-123", "CVE-2021-44228x", "", "abc"],
)
def test_invalid_cve_exits_with_two(capsys, no_network, bad_cve):
    with pytest.raises(SystemExit) as exit_info:
        main.main(["--cve", bad_cve])

    assert exit_info.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--cve" in captured.err


def test_missing_cve_exits_with_two(capsys, no_network):
    with pytest.raises(SystemExit) as exit_info:
        main.main([])

    assert exit_info.value.code == 2
    assert capsys.readouterr().out == ""


def test_unknown_argument_exits_with_two(capsys, no_network):
    with pytest.raises(SystemExit) as exit_info:
        main.main(["--cve", CVE_ID, "--url", "https://example.invalid"])

    assert exit_info.value.code == 2


@pytest.mark.parametrize("variant", [0, 16, -3, True, False, "5", 5.0, None])
def test_invalid_variant_exits_with_two(capsys, no_network, monkeypatch, variant):
    monkeypatch.setattr(main, "VARIANT_NUMBER", variant)

    assert main.main(["--cve", CVE_ID, "--input", str(SAMPLE_PATH)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "варіанта" in captured.err


def test_other_valid_variant_uses_its_rule(capsys, no_network, monkeypatch):
    monkeypatch.setattr(main, "VARIANT_NUMBER", 1)

    assert main.main(["--cve", CVE_ID, "--input", str(SAMPLE_PATH)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["variant"] == 1
    assert report["rule"]["field"] == "attackVector"
    assert report["decision"] == "review"


def test_network_mode_calls_client_once(capsys, monkeypatch, payload):
    fake = Mock(return_value=payload)
    monkeypatch.setattr(main.api_client, "fetch_response", fake)

    assert main.main(["--cve", CVE_ID]) == 0
    fake.assert_called_once_with(CVE_ID)
    assert json.loads(capsys.readouterr().out)["decision"] == "review"


def test_input_option_skips_network(capsys, monkeypatch):
    fake = Mock()
    monkeypatch.setattr(main.api_client, "fetch_response", fake)

    assert main.main(["--cve", CVE_ID, "--input", str(SAMPLE_PATH)]) == 0
    fake.assert_not_called()


def test_network_payload_not_found(capsys, monkeypatch):
    fake = Mock(return_value={"vulnerabilities": []})
    monkeypatch.setattr(main.api_client, "fetch_response", fake)

    assert main.main(["--cve", CVE_ID]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "not_found"


def http_error(status_code):
    response = Mock(spec=requests.Response)
    response.status_code = status_code
    return requests.exceptions.HTTPError("secret-details", response=response)


@pytest.mark.parametrize(
    ("error", "expected_text"),
    [
        (requests.exceptions.Timeout("secret-details"), "час очікування"),
        (requests.exceptions.ConnectionError("secret-details"), "з'єднатися"),
        (http_error(404), "404"),
        (http_error(500), "500"),
        (
            requests.exceptions.JSONDecodeError("secret-details", "{", 1),
            "JSON",
        ),
        (requests.exceptions.RequestException("secret-details"), "не вдався"),
    ],
)
def test_network_errors_exit_with_one(capsys, monkeypatch, error, expected_text):
    monkeypatch.setenv("NVD_API_KEY", "secret-key")
    monkeypatch.setattr(main.api_client, "fetch_response", Mock(side_effect=error))

    assert main.main(["--cve", CVE_ID]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert expected_text in captured.err
    assert "secret-details" not in captured.err
    assert "secret-key" not in captured.err
    assert "Traceback" not in captured.err


def test_invalid_network_payload_exits_with_one(capsys, monkeypatch):
    fake = Mock(return_value={"vulnerabilities": "text"})
    monkeypatch.setattr(main.api_client, "fetch_response", fake)

    assert main.main(["--cve", CVE_ID]) == 1
    assert capsys.readouterr().out == ""


def test_load_response_reads_utf8(tmp_path):
    path = tmp_path / "data.json"
    path.write_text('{"text": "Привіт"}', encoding="utf-8")

    assert main.load_response(path) == {"text": "Привіт"}
