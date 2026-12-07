"""Тести HTTP-клієнта NVD з підміною requests.get."""

from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client

CVE_ID = "CVE-2099-10001"
PAYLOAD = {"startIndex": 0, "totalResults": 0, "vulnerabilities": []}


def make_response(payload=None, status_code=200):
    """Створити двійник відповіді Requests."""
    response = Mock(spec=requests.Response)
    response.status_code = status_code
    response.headers = {"Content-Type": "application/json; charset=utf-8"}
    response.json.return_value = {} if payload is None else payload
    return response


def test_fetch_uses_expected_request(monkeypatch):
    response = make_response(PAYLOAD)
    fake_get = Mock(return_value=response)
    monkeypatch.setattr(api_client.requests, "get", fake_get)

    assert api_client.fetch_response(CVE_ID) == PAYLOAD
    fake_get.assert_called_once_with(
        "https://services.nvd.nist.gov/rest/json/cves/2.0",
        params={"cveId": CVE_ID},
        headers={"Accept": "application/json"},
        timeout=(3.05, 10),
        allow_redirects=False,
    )
    response.raise_for_status.assert_called_once_with()


def test_fetch_sends_api_key_in_header_only(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "fake-key-123")
    fake_get = Mock(return_value=make_response(PAYLOAD))
    monkeypatch.setattr(api_client.requests, "get", fake_get)

    api_client.fetch_response(CVE_ID)

    kwargs = fake_get.call_args.kwargs
    assert kwargs["headers"] == {
        "Accept": "application/json",
        "apiKey": "fake-key-123",
    }
    assert kwargs["params"] == {"cveId": CVE_ID}
    assert "fake-key-123" not in fake_get.call_args.args[0]


def test_build_headers_without_key():
    assert api_client.build_headers() == {"Accept": "application/json"}


def test_build_headers_with_key(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "fake-key-123")
    assert api_client.build_headers() == {
        "Accept": "application/json",
        "apiKey": "fake-key-123",
    }


def test_build_headers_strips_key(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "  fake-key-123  ")
    assert api_client.build_headers()["apiKey"] == "fake-key-123"


@pytest.mark.parametrize("value", ["", "   "])
def test_build_headers_ignores_blank_key(monkeypatch, value):
    monkeypatch.setenv("NVD_API_KEY", value)
    assert api_client.build_headers() == {"Accept": "application/json"}


def test_key_is_read_at_call_time(monkeypatch):
    assert "apiKey" not in api_client.build_headers()
    monkeypatch.setenv("NVD_API_KEY", "late-key")
    assert api_client.build_headers()["apiKey"] == "late-key"


@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.ConnectionError("network down"),
        requests.exceptions.Timeout("too slow"),
    ],
)
def test_network_errors_are_not_hidden(monkeypatch, error):
    monkeypatch.setattr(api_client.requests, "get", Mock(side_effect=error))
    with pytest.raises(type(error)):
        api_client.fetch_response(CVE_ID)


def test_http_error_is_raised(monkeypatch):
    response = make_response(status_code=500)
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "500 Server Error", response=response
    )
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    with pytest.raises(requests.exceptions.HTTPError) as info:
        api_client.fetch_response(CVE_ID)
    assert info.value.response.status_code == 500
    response.json.assert_not_called()


def test_redirect_status_is_rejected(monkeypatch):
    response = make_response(status_code=302)
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    with pytest.raises(requests.exceptions.HTTPError):
        api_client.fetch_response(CVE_ID)
    response.json.assert_not_called()


def test_invalid_json_is_raised(monkeypatch):
    response = make_response()
    response.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON", "{", 1
    )
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    with pytest.raises(requests.exceptions.JSONDecodeError):
        api_client.fetch_response(CVE_ID)


def test_real_network_is_blocked():
    with pytest.raises(AttributeError):
        requests.get("https://example.invalid")
