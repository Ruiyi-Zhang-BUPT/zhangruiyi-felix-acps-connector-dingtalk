"""Behavior tests for the ACPs-native DingTalk group robot connector."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.parse
from pathlib import Path

import pytest

from acps_connector_dingtalk import (
    CAPABILITIES,
    CONNECTOR,
    ConnectorError,
    ConnectorInputError,
    ConnectorUnavailableError,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CAPABILITY = "deerflow.dingtalk.send_message"
TOKEN = "test-access-token"
SECRET = "SEC-test-signing-secret"


def _configure(monkeypatch, server, *, token: str = TOKEN, secret: str = SECRET) -> None:
    monkeypatch.setenv(
        "DINGTALK_WEBHOOK_URL",
        f"http://127.0.0.1:{server.server_port}/robot/send?access_token={token}",
    )
    monkeypatch.setenv("DINGTALK_SECRET", secret)


def _ok(_n: int, _request: dict) -> tuple[int, dict]:
    return 200, {"errcode": 0, "errmsg": "ok"}


def _query(request: dict) -> dict[str, str]:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request["path"]).query))


def _body(request: dict) -> dict:
    return json.loads(request["body"].decode("utf-8"))


def test_capabilities_match_the_manifest_contract():
    manifest = json.loads((REPO_ROOT / "acps-connector.json").read_text(encoding="utf-8"))
    assert manifest["connector_id"] == "deerflow.dingtalk"
    assert manifest["entrypoint"] == "acps_connector_dingtalk:CONNECTOR"
    assert manifest["capabilities"] == CAPABILITIES == CONNECTOR.capabilities()
    for capability in manifest["capabilities"]:
        assert capability["id"].startswith("deerflow.dingtalk.")
        assert capability["input_schema"]["type"] == "object"
        assert len(capability["allowed_purposes"]) >= 2


def test_capabilities_returns_a_defensive_copy():
    first = CONNECTOR.capabilities()
    first[0]["allowed_purposes"].append("tampered")
    first[0]["input_schema"]["required"].clear()
    assert CONNECTOR.capabilities() == CAPABILITIES


def test_sends_a_signed_text_message(monkeypatch, http_server):
    server = http_server(_ok)
    _configure(monkeypatch, server)

    result = CONNECTOR.invoke(CAPABILITY, {"content": "hello group"})

    assert result == {"sent": True}
    assert len(server.requests) == 1
    request = server.requests[0]
    assert request["method"] == "POST"
    parts = urllib.parse.urlsplit(request["path"])
    assert parts.path == "/robot/send"
    query = _query(request)
    assert query["access_token"] == TOKEN
    assert query["timestamp"].isdigit() and len(query["timestamp"]) == 13
    assert abs(int(query["timestamp"]) - int(time.time() * 1000)) < 5_000
    string_to_sign = f"{query['timestamp']}\n{SECRET}"
    expected = base64.b64encode(
        hmac.new(SECRET.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha256).digest()
    ).decode("ascii")
    assert query["sign"] == expected
    assert _body(request) == {"msgtype": "text", "text": {"content": "hello group"}}
    assert request["headers"]["content-type"].startswith("application/json")


def test_sends_markdown_with_title(monkeypatch, http_server):
    server = http_server(_ok)
    _configure(monkeypatch, server)

    result = CONNECTOR.invoke(
        CAPABILITY, {"content": "## Release\n- shipped", "message_type": "markdown", "title": "Release"}
    )

    assert result == {"sent": True}
    request = server.requests[0]
    assert _body(request) == {
        "msgtype": "markdown",
        "markdown": {"title": "Release", "text": "## Release\n- shipped"},
    }
    # A fresh signature is produced for every delivery.
    assert _query(request)["sign"]


def test_provider_error_code_is_reported_and_not_a_success(monkeypatch, http_server):
    server = http_server(lambda n, r: (200, {"errcode": 310000, "errmsg": "sign not match"}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorError) as excinfo:
        CONNECTOR.invoke(CAPABILITY, {"content": "hello"})

    assert not isinstance(excinfo.value, ConnectorUnavailableError)
    assert "310000" in str(excinfo.value)


def test_http_failure_is_reported_without_leaking_the_token(monkeypatch, http_server):
    server = http_server(lambda n, r: (500, {"errcode": -1}))
    _configure(monkeypatch, server, token="super-secret-access-token")

    with pytest.raises(ConnectorError) as excinfo:
        CONNECTOR.invoke(CAPABILITY, {"content": "hello"})

    message = str(excinfo.value)
    assert "HTTP 500" in message
    assert "super-secret-access-token" not in message
    assert SECRET not in message


def test_redirect_is_not_followed(monkeypatch, http_server):
    server = http_server(lambda n, r: (302, {"errcode": 0, "errmsg": "moved"}))
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorError):
        CONNECTOR.invoke(CAPABILITY, {"content": "hello"})

    assert len(server.requests) == 1


@pytest.mark.parametrize("missing", ["DINGTALK_WEBHOOK_URL", "DINGTALK_SECRET"])
def test_missing_credential_is_capability_unavailable(monkeypatch, http_server, missing):
    server = http_server(_ok)
    _configure(monkeypatch, server)
    monkeypatch.delenv(missing)

    with pytest.raises(ConnectorUnavailableError) as excinfo:
        CONNECTOR.invoke(CAPABILITY, {"content": "hello"})

    assert excinfo.value.code == "CAPABILITY_UNAVAILABLE"
    assert str(excinfo.value).startswith("CAPABILITY_UNAVAILABLE:")
    assert server.requests == []


def test_webhook_without_access_token_is_unavailable(monkeypatch):
    monkeypatch.setenv("DINGTALK_WEBHOOK_URL", "https://oapi.dingtalk.com/robot/send")
    monkeypatch.setenv("DINGTALK_SECRET", SECRET)

    with pytest.raises(ConnectorUnavailableError):
        CONNECTOR.invoke(CAPABILITY, {"content": "hello"})


def test_plain_http_to_a_non_loopback_host_is_rejected(monkeypatch):
    monkeypatch.setenv("DINGTALK_WEBHOOK_URL", "http://example.invalid/robot/send?access_token=x")
    monkeypatch.setenv("DINGTALK_SECRET", SECRET)

    with pytest.raises(ConnectorUnavailableError):
        CONNECTOR.invoke(CAPABILITY, {"content": "hello"})


@pytest.mark.parametrize(
    "payload",
    [
        {"content": ""},
        {"content": "   "},
        {"content": 5},
        {"content": "x", "message_type": "card"},
        {"content": "x", "title": ""},
        {"content": "x", "title": "x" * 101},
        {"content": "x", "extra": 1},
        {"content": "x" * 2049},
        {"content": "é" * 1025},
        "not a dict",
        None,
    ],
)
def test_invalid_payloads_are_rejected(monkeypatch, http_server, payload):
    server = http_server(_ok)
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorInputError):
        CONNECTOR.invoke(CAPABILITY, payload)

    assert server.requests == []


def test_text_limit_counts_utf8_bytes(monkeypatch, http_server):
    server = http_server(_ok)
    _configure(monkeypatch, server)

    assert CONNECTOR.invoke(CAPABILITY, {"content": "é" * 1024}) == {"sent": True}
    assert _body(server.requests[0])["text"]["content"] == "é" * 1024

    with pytest.raises(ConnectorInputError):
        CONNECTOR.invoke(CAPABILITY, {"content": "é" * 1024 + "x"})
    assert len(server.requests) == 1


def test_unknown_capability_is_rejected(monkeypatch, http_server):
    server = http_server(_ok)
    _configure(monkeypatch, server)

    with pytest.raises(ConnectorInputError):
        CONNECTOR.invoke("deerflow.dingtalk.not_a_capability", {"content": "hello"})

    assert server.requests == []
