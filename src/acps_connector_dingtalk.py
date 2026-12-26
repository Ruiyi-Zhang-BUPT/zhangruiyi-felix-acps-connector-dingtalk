"""ACPs-native connector: DingTalk custom group robot notifications.

A direct rewrite of DeerFlow's former ``dingtalk`` capability against the
official custom robot webhook, using only the Python standard library.  The
module exposes the ACPs connector object ``CONNECTOR`` with ``capabilities()``
and ``invoke(capability_id, payload)``.  It does not define a network service
or any protocol server; the shared runtime imports it in-process.

Configuration (read on every invoke, never accepted as payload fields):

* ``DINGTALK_WEBHOOK_URL`` - the full robot webhook URL, including the
  ``access_token`` query parameter.
* ``DINGTALK_SECRET`` - the robot's signing secret (``SEC...``).

Official API: https://open.dingtalk.com/document/orgapp/custom-robot-access
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

CONNECTOR_ID = "deerflow.dingtalk"
VERSION = "0.1.0"
USER_AGENT = "zhangruiyi-felix-acps-connector-dingtalk/0.1.0"

CAPABILITY_ID = "deerflow.dingtalk.send_message"
TEXT_LIMIT_BYTES = 2048
MARKDOWN_LIMIT_BYTES = 2048
TITLE_MAX_CHARS = 100
DEFAULT_TITLE = "Notification"
MAX_RESPONSE_BYTES = 2_000_000
TIMEOUT_SECONDS = 20
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

CAPABILITIES: list[dict[str, Any]] = [
    {
        "id": CAPABILITY_ID,
        "title": "钉钉群通知",
        "description": (
            "向已配置的钉钉自定义群机器人发送文本或 Markdown 消息（原 send_message 语义）。"
            "使用官方 webhook 的加签方式；不读取聊天、文档或日历。"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "消息正文；text 与 markdown 均最多 2048 UTF-8 字节",
                },
                "message_type": {
                    "type": "string",
                    "enum": ["text", "markdown"],
                    "default": "text",
                    "description": "消息类型，默认 text",
                },
                "title": {
                    "type": "string",
                    "default": DEFAULT_TITLE,
                    "description": "markdown 标题（1-100 字符）；text 消息只校验不发送",
                },
            },
            "required": ["content"],
            "additionalProperties": False,
        },
        "allowed_purposes": ["notify.group", "alert.delivery"],
        "max_data_class": "internal",
        "allow_raw_sensitive": False,
        "retention_days": 30,
    }
]


class ConnectorError(RuntimeError):
    """A provider call failed; the runtime records it and fails closed."""


class ConnectorInputError(ConnectorError, ValueError):
    """The payload or capability id violates the declared contract."""


class ConnectorUnavailableError(ConnectorError):
    """Required configuration/credential is missing; nothing was sent."""

    code = "CAPABILITY_UNAVAILABLE"

    def __init__(self, message: str) -> None:
        super().__init__(f"CAPABILITY_UNAVAILABLE: {message}")


def _validate_payload(payload: Any) -> tuple[str, str, str]:
    if not isinstance(payload, dict):
        raise ConnectorInputError("payload must be a JSON object")
    unknown = sorted(set(payload) - {"content", "message_type", "title"})
    if unknown:
        raise ConnectorInputError(f"unknown field(s): {', '.join(unknown)}")
    content = payload.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ConnectorInputError("content must be a non-empty string")
    message_type = payload.get("message_type", "text")
    if message_type not in ("text", "markdown"):
        raise ConnectorInputError("message_type must be 'text' or 'markdown'")
    title = payload.get("title", DEFAULT_TITLE)
    if not isinstance(title, str) or not title.strip() or len(title) > TITLE_MAX_CHARS:
        raise ConnectorInputError(
            f"title must be a non-empty string of at most {TITLE_MAX_CHARS} characters"
        )
    limit = TEXT_LIMIT_BYTES if message_type == "text" else MARKDOWN_LIMIT_BYTES
    if len(content.encode("utf-8")) > limit:
        raise ConnectorInputError(
            f"content must be at most {limit} UTF-8 bytes for {message_type}"
        )
    return content, message_type, title


def _configured_webhook() -> tuple[str, str]:
    webhook_url = os.environ.get("DINGTALK_WEBHOOK_URL", "").strip()
    secret = os.environ.get("DINGTALK_SECRET", "").strip()
    if not webhook_url or not secret:
        raise ConnectorUnavailableError(
            "dingtalk connector is not configured: set DINGTALK_WEBHOOK_URL and DINGTALK_SECRET"
        )
    parts = urllib.parse.urlsplit(webhook_url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ConnectorUnavailableError("DINGTALK_WEBHOOK_URL must be an http(s) URL")
    host = (parts.hostname or "").lower()
    if parts.scheme == "http" and host not in _LOOPBACK_HOSTS:
        raise ConnectorUnavailableError(
            "DINGTALK_WEBHOOK_URL must use https unless it targets a loopback test server"
        )
    query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
    if not query.get("access_token", [""])[0]:
        raise ConnectorUnavailableError(
            "DINGTALK_WEBHOOK_URL must contain the robot access_token query parameter"
        )
    return webhook_url, secret


def _signed_url(webhook_url: str, secret: str, *, now_ms: int | None = None) -> str:
    """Append ``timestamp`` and ``sign`` as required by DingTalk custom robots."""
    timestamp = str(int(time.time() * 1000) if now_ms is None else now_ms)
    string_to_sign = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), string_to_sign, hashlib.sha256).digest()
    signature = base64.b64encode(digest).decode("ascii")
    parts = urllib.parse.urlsplit(webhook_url)
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if key not in ("timestamp", "sign")
    ]
    query.append(("timestamp", timestamp))
    query.append(("sign", signature))
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), "")
    )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so the token-bearing URL is never replayed elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def _post_json(url: str, body: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            status = response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise ConnectorError(
            f"dingtalk HTTP {exc.code}; check robot settings, signature and rate limits"
        ) from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        raise ConnectorError(
            "dingtalk network request failed; delivery may be unknown, check before retrying"
        ) from None
    if not 200 <= status < 300:
        raise ConnectorError(
            f"dingtalk HTTP {status}; check robot settings, signature and rate limits"
        )
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ConnectorError("dingtalk response exceeds the size limit")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ConnectorError("dingtalk returned an invalid JSON response") from None
    if not isinstance(parsed, dict):
        raise ConnectorError("dingtalk returned an invalid JSON response")
    return parsed


class Connector:
    """The ACPs connector object referenced by the manifest entrypoint."""

    connector_id = CONNECTOR_ID
    version = VERSION

    def capabilities(self) -> list[dict[str, Any]]:
        """Return a defensive copy of the declared capabilities."""
        return copy.deepcopy(CAPABILITIES)

    def invoke(self, capability_id: str, payload: dict) -> dict[str, Any]:
        """Send a group notification through the signed custom robot webhook."""
        if capability_id != CAPABILITY_ID:
            raise ConnectorInputError(f"unknown capability: {capability_id!r}")
        content, message_type, title = _validate_payload(payload)
        webhook_url, secret = _configured_webhook()
        target = _signed_url(webhook_url, secret)
        if message_type == "markdown":
            body: dict[str, Any] = {
                "msgtype": "markdown",
                "markdown": {"title": title, "text": content},
            }
        else:
            body = {"msgtype": "text", "text": {"content": content}}
        data = _post_json(target, body)
        code = data.get("errcode")
        if type(code) is not int or code != 0:
            shown = code if type(code) is int else "unknown"
            raise ConnectorError(f"dingtalk rejected the message (errcode {shown})")
        return {"sent": True}


CONNECTOR = Connector()
