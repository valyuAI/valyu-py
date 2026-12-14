"""
Webhook signature verification for Valyu API.

Every verifier here returns ``False`` for any input it cannot verify (missing
or malformed headers, non-ASCII header values, a non-UTF-8 body, a bad secret)
and never raises, so it is safe to call directly on untrusted request data.
"""

import base64
import binascii
import hashlib
import hmac
import time
from typing import Any, Mapping, Optional, Union

# Standard Webhooks timestamps are whole Unix seconds. 15 digits is far beyond
# any real timestamp and keeps the integer conversion cheap.
_MAX_TIMESTAMP_DIGITS = 15


def _body_bytes(payload: Any) -> Optional[bytes]:
    """The raw body as bytes. A ``str`` is encoded as UTF-8; bytes are used as received."""
    if isinstance(payload, (bytes, bytearray, memoryview)):
        return bytes(payload)
    if isinstance(payload, str):
        try:
            return payload.encode("utf-8")
        except UnicodeError:
            return None
    return None


def _utf8(value: Any) -> Optional[bytes]:
    """A non-empty header value or secret as UTF-8 bytes, else ``None``."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return value.encode("utf-8")
    except UnicodeError:
        return None


def _legacy_signature_valid(body: bytes, signature: bytes, timestamp: bytes, secret: bytes) -> bool:
    """``sha256=<hex>`` HMAC-SHA256 keyed by the secret over ``<timestamp>.<raw body>``."""
    expected = b"sha256=" + hmac.new(
        secret, timestamp + b"." + body, hashlib.sha256
    ).hexdigest().encode("ascii")
    return hmac.compare_digest(expected, signature)


def _standard_signature_valid(
    body: bytes, signature: bytes, timestamp: bytes, secret: str, webhook_id: bytes
) -> bool:
    """Standard Webhooks ``v1,<base64>`` over ``<webhook-id>.<timestamp>.<raw body>``.

    The key is the base64-decoded secret, with any ``whsec_`` prefix removed.
    The header may list several space-separated signatures; any one may match.
    """
    raw_secret = secret[len("whsec_"):] if secret.startswith("whsec_") else secret
    if not raw_secret or not raw_secret.isascii():
        return False
    try:
        key = base64.b64decode(raw_secret, validate=True)
    except (binascii.Error, ValueError):
        return False
    if not key:
        return False

    digest = hmac.new(key, webhook_id + b"." + timestamp + b"." + body, hashlib.sha256).digest()
    expected = b"v1," + base64.b64encode(digest)
    # Check every candidate so the time taken does not depend on which one matched.
    matched = False
    for candidate in signature.split():
        if hmac.compare_digest(expected, candidate):
            matched = True
    return matched


def _timestamp_fresh(timestamp: str, tolerance_seconds: Optional[float], now: Optional[float]) -> bool:
    """True when ``timestamp`` is whole ASCII Unix seconds inside the replay window."""
    if not (
        timestamp.isascii()
        and timestamp.isdigit()
        and len(timestamp) <= _MAX_TIMESTAMP_DIGITS
    ):
        return False
    if tolerance_seconds is None:
        return True
    current = time.time() if now is None else now
    return abs(current - int(timestamp)) <= tolerance_seconds


def verify_contents_webhook(
    payload: Union[bytes, str],
    signature: str,
    timestamp: str,
    secret: str,
) -> bool:
    """
    Verify the X-Webhook-Signature of a Contents API webhook request.

    Store the webhook_secret returned when creating a job with webhook_url,
    then use it to verify incoming webhook requests.

    Args:
        payload: Raw request body (bytes or str).
        signature: X-Webhook-Signature header value (format: sha256={hmac_hex}).
        timestamp: X-Webhook-Timestamp header value (Unix seconds).
        secret: webhook_secret from job creation.

    Returns:
        True if signature is valid. False for any invalid or malformed input.
    """
    try:
        body = _body_bytes(payload)
        sig = _utf8(signature)
        ts = _utf8(timestamp)
        key = _utf8(secret)
        if body is None or sig is None or ts is None or key is None:
            return False
        return _legacy_signature_valid(body, sig, ts, key)
    except Exception:
        return False


def verify_monitor_webhook(
    payload: Union[bytes, str],
    signature_or_headers: Union[Optional[str], Mapping[str, str]],
    timestamp_or_secret: Optional[str],
    secret: Optional[str] = None,
    *,
    webhook_id: Optional[str] = None,
    tolerance_seconds: Optional[float] = 300,
    now: Optional[float] = None,
) -> bool:
    """
    Verify the signature of a Monitor API webhook request.

    Can be called in one line with request headers::

        verify_monitor_webhook(raw_body, request.headers, webhook_secret)

    or explicitly with individual header values::

        verify_monitor_webhook(raw_body, signature, timestamp, webhook_secret, webhook_id=...)

    Supports both Standard Webhooks (``webhook-id``, ``webhook-timestamp``,
    ``webhook-signature``) and legacy Valyu headers (``X-Valyu-Timestamp``,
    ``X-Valyu-Signature``). Never raises; returns ``False`` for any invalid input.
    """
    if signature_or_headers is not None and not isinstance(signature_or_headers, (str, bytes)):
        # Headers mode: any headers object (dict, Starlette, Werkzeug, Django).
        return verify_monitor_webhook_headers(
            payload,
            signature_or_headers,  # type: ignore[arg-type]
            timestamp_or_secret if secret is None else secret,  # type: ignore[arg-type]
            tolerance_seconds=tolerance_seconds,
            now=now,
        )
    if secret is None:
        return False
    signature = signature_or_headers
    timestamp = timestamp_or_secret
    try:
        body = _body_bytes(payload)
        sig = _utf8(signature)
        ts = _utf8(timestamp)
        if body is None or sig is None or ts is None or not isinstance(secret, str) or not secret:
            return False
        if not _timestamp_fresh(timestamp, tolerance_seconds, now):  # type: ignore[arg-type]
            return False

        if webhook_id is not None:
            msg_id = _utf8(webhook_id)
            if msg_id is None:
                return False
            return _standard_signature_valid(body, sig, ts, secret, msg_id)

        key = _utf8(secret)
        if key is None:
            return False
        return _legacy_signature_valid(body, sig, ts, key)
    except Exception:
        return False


def _header(headers: Mapping[str, str], name: str) -> Optional[str]:
    """Case-insensitive header lookup that works on dicts and framework header objects."""
    value = None
    try:
        value = headers.get(name)
    except Exception:
        value = None
    if value is None:
        try:
            for key, candidate in headers.items():
                if isinstance(key, str) and key.lower() == name:
                    value = candidate
                    break
        except Exception:
            return None
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    return value if isinstance(value, str) else None


def verify_monitor_webhook_headers(
    payload: Union[bytes, str],
    headers: Mapping[str, str],
    secret: str,
    *,
    tolerance_seconds: Optional[float] = 300,
    now: Optional[float] = None,
) -> bool:
    """
    Verify a Monitor API webhook request from its headers.

    Reads the Standard Webhooks headers (``webhook-id``, ``webhook-timestamp``,
    ``webhook-signature``) and, if those are absent or do not verify, the Valyu
    headers (``X-Valyu-Signature``, ``X-Valyu-Timestamp``). Header names are
    matched case-insensitively, so a plain dict or a framework's headers object
    (Flask, Django, Starlette, FastAPI) both work.

    Args:
        payload: Raw request body (bytes or str), not parsed JSON.
        headers: The request headers.
        secret: The monitor's ``webhook_secret``.
        tolerance_seconds: Replay window in seconds (default 300). Pass ``None`` to disable.
        now: Current Unix timestamp in seconds (for deterministic tests).

    Returns:
        True if either signature and its timestamp are valid. Never raises.
    """
    if headers is None:
        return False

    webhook_id = _header(headers, "webhook-id")
    if webhook_id is not None and verify_monitor_webhook(
        payload,
        _header(headers, "webhook-signature"),
        _header(headers, "webhook-timestamp"),
        secret,
        webhook_id=webhook_id,
        tolerance_seconds=tolerance_seconds,
        now=now,
    ):
        return True

    return verify_monitor_webhook(
        payload,
        _header(headers, "x-valyu-signature"),
        _header(headers, "x-valyu-timestamp"),
        secret,
        tolerance_seconds=tolerance_seconds,
        now=now,
    )
