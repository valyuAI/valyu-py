"""Unit tests for the Monitor API client and Monitor webhook signature verification."""

import hashlib
import hmac
from unittest.mock import MagicMock

import pytest

from valyu import (
    Valyu,
    verify_contents_webhook,
    verify_monitor_webhook,
    verify_monitor_webhook_headers,
)

MONITOR_ID = "8f3c2a10-5b1e-4c3a-9d2e-7a1b6c0d4e11"
ALERT_ID = "c41d9e02-7f6a-4b8e-a1d3-5e2f9c0b7a64"

MONITOR_DICT = {
    "id": MONITOR_ID,
    "name": "CRISPR delivery",
    "query": "in vivo CRISPR base editing",
    "sources": ["arxiv", "pubmed", "patents_us", "patents_eu"],
    "active": True,
    "webhook_url": "https://example.com/hooks/valyu",
    "email_alerts": True,
    "email_recipients": ["alice@example.com"],
    "digest": None,
    "deep_research": None,
    "created_at": "2026-10-28T10:00:00.118+00:00",
    "updated_at": "2026-10-28T10:00:00.118+00:00",
}


def _mock_response(status_code: int, payload: dict, headers: dict | None = None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    resp.json.return_value = payload
    resp.headers = headers or {}
    return resp


def _make_client():
    session = MagicMock()
    session.headers = {}
    client = Valyu(api_key="val_test", session=session, max_rate_limit_retries=2)
    return client, session


def test_monitor_create_sends_only_set_fields_and_explicit_nulls():
    client, session = _make_client()
    session.post.return_value = _mock_response(
        201, {**MONITOR_DICT, "webhook_secret": "s" * 64}
    )

    res = client.monitor.create(
        "in vivo CRISPR base editing",
        name="CRISPR delivery",
        sources=["arxiv", "pubmed", "patents_us", "patents_eu"],
        active=True,
        webhook_url="https://example.com/hooks/valyu",
        pause_at="2026-12-01T00:00:00Z",
        email_alerts=True,
        email_recipients=["alice@example.com"],
        extract={"schema": {"type": "object", "properties": {"method": {"type": "string"}}}},
        digest=None,
    )

    assert res.success is True
    assert res.monitor is not None
    assert res.monitor.id == MONITOR_ID
    assert res.monitor.webhook_secret == "s" * 64
    sent = session.post.call_args.kwargs["json"]
    assert sent == {
        "query": "in vivo CRISPR base editing",
        "name": "CRISPR delivery",
        "sources": ["arxiv", "pubmed", "patents_us", "patents_eu"],
        "active": True,
        "webhook_url": "https://example.com/hooks/valyu",
        "pause_at": "2026-12-01T00:00:00Z",
        "email_alerts": True,
        "email_recipients": ["alice@example.com"],
        "extract": {"schema": {"type": "object", "properties": {"method": {"type": "string"}}}},
        "digest": None,
    }

    session.post.reset_mock()
    client.monitor.create("q", sources=None, name=None)
    assert session.post.call_args.kwargs["json"] == {
        "query": "q",
        "name": None,
        "sources": None,
    }


def test_monitor_create_retries_429_and_parses_rfc9457_problem():
    client, session = _make_client()
    session.post.side_effect = [
        _mock_response(429, {"error": "rate_limited", "retry_after": 0}, {"Retry-After": "0"}),
        _mock_response(201, MONITOR_DICT),
    ]
    res = client.monitor.create("q")
    assert res.success is True
    assert session.post.call_count == 2

    session.post.side_effect = None
    session.post.return_value = _mock_response(
        409,
        {
            "code": "monitor_exists",
            "detail": "You already have a monitor with this query.",
            "hint": "Update it instead.",
            "retryable": False,
            "instance": "tx_abc",
            "recovery": {"monitor_id": MONITOR_ID},
            "field_errors": [{"field": "query", "error": "duplicate"}],
        },
    )
    err = client.monitor.create("q")
    assert err.success is False
    assert err.status_code == 409
    assert err.code == "monitor_exists"
    assert err.request_id == "tx_abc"
    assert err.recovery == {"monitor_id": MONITOR_ID}
    assert err.field_errors is not None and err.field_errors[0].field == "query"


SPEND_CAP_HINT = "Raise this key's spend cap on the API keys page, then resume the monitor."


@pytest.mark.parametrize(
    "body, expected_error",
    [
        (
            {"code": "spend_cap_reached", "detail": "Spend cap reached", "hint": SPEND_CAP_HINT},
            f"Spend cap reached. {SPEND_CAP_HINT}",
        ),
        ({"code": "spend_cap_reached", "detail": "Spend cap reached"}, "Spend cap reached"),
    ],
)
def test_monitor_failure_error_carries_the_problem_hint(body, expected_error):
    """`error` must say what to do next, not just "Spend cap reached".

    Fails if the hint is dropped from `error` (callers who only log `error` lose the
    fix) or if a problem without a hint gets a dangling suffix.
    """
    client, session = _make_client()
    session.post.return_value = _mock_response(402, body)

    res = client.monitor.create("q")

    assert res.success is False
    assert res.status_code == 402
    assert res.code == "spend_cap_reached"
    assert res.error == expected_error
    assert res.hint == body.get("hint")


@pytest.mark.parametrize(
    "reason", [None, "spend_cap_reached", "insufficient_credits", "subscription_required", "some_future_reason"]
)
def test_monitor_paused_reason_parses_known_and_future_values(reason):
    """`paused_reason` tells the caller why the system paused a monitor.

    Fails if the field is dropped from `Monitor`, made a closed enum (a reason the
    API adds later would then fail the parse and lose the whole monitor), or made
    non-nullable (an active or user-paused monitor would fail to parse).
    """
    client, session = _make_client()
    body = {**MONITOR_DICT, "active": reason is None, "paused_reason": reason}
    session.get.return_value = _mock_response(200, body)

    monitor = client.monitor.get(MONITOR_ID).monitor

    assert type(monitor).__name__ == "Monitor"
    assert monitor.paused_reason == reason


def test_monitor_digest_and_deep_research_round_trip_as_null_or_object():
    """`digest` and `deep_research` are each null (off) or an object (on).

    Protects against regressions where a monitor with a feature off fails to parse
    (or is turned into an empty object), where the set objects lose their fields,
    where `update(deep_research=None)` drops the null instead of sending it (so
    research could never be turned off), or where an omitted argument is sent.
    """
    client, session = _make_client()

    session.get.return_value = _mock_response(200, MONITOR_DICT)
    off = client.monitor.get(MONITOR_ID).monitor
    assert type(off).__name__ == "Monitor"
    assert off.digest is None and off.deep_research is None

    on_dict = {
        **MONITOR_DICT,
        "digest": {
            "every": "week",
            "at": "09:00",
            "timezone": "Europe/London",
            "days": [1, 4],
            "next_run_at": "2026-12-14T09:00:00Z",
        },
        "deep_research": {"mode": "fast", "query": "Summarise the week", "settings": {"model": "x"}},
    }
    session.get.return_value = _mock_response(200, on_dict)
    on = client.monitor.get(MONITOR_ID).monitor
    assert type(on).__name__ == "Monitor"
    assert on.digest is not None and type(on.digest).__name__ == "MonitorDigest"
    assert (on.digest.every, on.digest.at, on.digest.timezone, on.digest.days, on.digest.next_run_at) == (
        "week", "09:00", "Europe/London", [1, 4], "2026-12-14T09:00:00Z",
    )
    assert on.deep_research is not None and type(on.deep_research).__name__ == "MonitorDeepResearch"
    assert (on.deep_research.mode, on.deep_research.query, on.deep_research.settings) == (
        "fast", "Summarise the week", {"model": "x"},
    )

    session.post.return_value = _mock_response(201, on_dict)
    client.monitor.create(
        "q",
        digest={"every": "week", "at": "09:00", "timezone": "Europe/London", "days": [1, 4]},
        deep_research={},
    )
    assert session.post.call_args.kwargs["json"] == {
        "query": "q",
        "digest": {"every": "week", "at": "09:00", "timezone": "Europe/London", "days": [1, 4]},
        "deep_research": {},
    }

    session.patch.return_value = _mock_response(200, MONITOR_DICT)
    client.monitor.update(MONITOR_ID, deep_research=None)
    assert session.patch.call_args.kwargs["json"] == {"deep_research": None}
    client.monitor.update(MONITOR_ID, digest=None, deep_research={"mode": "heavy"})
    assert session.patch.call_args.kwargs["json"] == {"digest": None, "deep_research": {"mode": "heavy"}}


def test_monitor_list_get_update_delete_and_webhooks():
    client, session = _make_client()

    session.get.return_value = _mock_response(200, {"monitors": [MONITOR_DICT], "has_more": False})
    listed = client.monitor.list(limit=20, offset=40)
    assert listed.success is True
    assert listed.monitors is not None and len(listed.monitors) == 1
    assert session.get.call_args.kwargs["params"] == {"limit": 20, "offset": 40}

    session.get.return_value = _mock_response(200, MONITOR_DICT)
    got = client.monitor.get("a/b c")
    assert got.success is True
    assert session.get.call_args.args[0].endswith("/monitor/a%2Fb%20c")

    session.patch.return_value = _mock_response(200, {**MONITOR_DICT, "active": False, "email_recipients": None})
    upd = client.monitor.update(MONITOR_ID, active=False, email_recipients=None)
    assert upd.success is True
    assert session.patch.call_args.kwargs["json"] == {"active": False, "email_recipients": None}

    session.post.return_value = _mock_response(200, {"delivered": False, "status_code": 500, "error": "http 500"})
    wh = client.monitor.test_webhook(MONITOR_ID)
    assert wh.success is True
    assert wh.delivered is False
    assert wh.status_code == 200
    assert wh.receiver_status_code == 500
    assert wh.receiver_error == "http 500"
    assert wh.error is None

    session.post.return_value = _mock_response(200, {**MONITOR_DICT, "webhook_secret": "n" * 64})
    rot = client.monitor.rotate_webhook_secret(MONITOR_ID)
    assert rot.success is True and rot.monitor.webhook_secret == "n" * 64

    session.delete.return_value = _mock_response(200, {"id": MONITOR_ID, "deleted": True})
    deleted = client.monitor.delete(MONITOR_ID)
    assert deleted.success is True and deleted.deleted is True


def test_monitor_alerts_and_feedback():
    client, session = _make_client()

    alert_dict = {
        "id": ALERT_ID,
        "monitor_id": MONITOR_ID,
        "monitor_name": "CRISPR delivery",
        "query": "in vivo CRISPR base editing",
        "item": {
            "title": "Paper",
            "url": "https://arxiv.org/abs/2610.31703",
            "authors": ["A. Author"],
            "published_at": "2026-10-28",
            "doi": None,
            "source": "arxiv",
            "categories": ["q-bio"],
            "journal": None,
        },
        "score": 0.96,
        "status": "started",
        "status_reason": None,
        "deepresearch_id": "dr_1",
        "matched_at": "2026-10-28T11:37:00Z",
        "started_at": "2026-10-28T11:37:36Z",
    }

    session.get.return_value = _mock_response(200, {"alerts": [alert_dict], "has_more": False})
    alerts = client.monitor.alerts.list(monitor_id=MONITOR_ID, status="started", limit=5)
    assert alerts.success is True and len(alerts.alerts) == 1
    assert session.get.call_args.kwargs["params"] == {
        "monitor_id": MONITOR_ID,
        "status": "started",
        "limit": 5,
    }

    session.get.return_value = _mock_response(200, alert_dict)
    one = client.monitor.alerts.get(ALERT_ID)
    assert one.success is True and one.alert.deepresearch_id == "dr_1"

    fb_dict = {
        "alert_id": ALERT_ID,
        "item_title": "Paper",
        "is_match": False,
        "feedback": "Mentioned in passing",
        "created_at": "2026-10-28T12:00:00Z",
    }
    session.post.return_value = _mock_response(200, fb_dict)
    sub = client.monitor.feedback.submit(ALERT_ID, is_match=False, feedback="Mentioned in passing")
    assert sub.success is True and sub.feedback.is_match is False

    session.get.return_value = _mock_response(200, {"feedback": None})
    fb_get = client.monitor.feedback.get(ALERT_ID)
    assert fb_get.success is True and fb_get.feedback is None

    session.delete.return_value = _mock_response(200, {"alert_id": ALERT_ID, "deleted": True})
    fb_del = client.monitor.feedback.delete(ALERT_ID)
    assert fb_del.success is True and fb_del.deleted is True

    session.get.return_value = _mock_response(200, {"feedback": [fb_dict], "has_more": False})
    fb_list = client.monitor.feedback.list(MONITOR_ID, limit=100)
    assert fb_list.success is True and len(fb_list.feedback) == 1


def test_monitor_429_failure_reads_retry_after_from_body():
    """A final 429 must report the body's retry_after, not the 1-second default."""
    session = MagicMock()
    session.headers = {}
    client = Valyu(api_key="val_test", session=session, max_rate_limit_retries=0)
    session.post.return_value = _mock_response(429, {"error": "rate_limited", "retry_after": 7})

    res = client.monitor.create("q")

    assert res.success is False and res.status_code == 429
    assert res.rate_limit is not None and res.rate_limit.retry_after == 7


def test_monitor_create_keeps_webhook_secret_when_201_body_does_not_match_model():
    """A 201 is a created monitor: a body the model cannot validate must not discard its one-time secret."""
    client, session = _make_client()
    session.post.return_value = _mock_response(
        201,
        {
            **MONITOR_DICT,
            "active": {"not": "a bool"},
            "webhook_secret": "w" * 64,
            "future_field": {"nested": [1, 2]},
        },
    )

    res = client.monitor.create("q", webhook_url="https://example.com/hooks/valyu")

    assert res.success is True and res.status_code == 201
    assert res.monitor.webhook_secret == "w" * 64
    assert res.monitor.id == MONITOR_ID
    assert getattr(res.monitor, "future_field") == {"nested": [1, 2]}

def test_monitor_alert_parses_null_score_and_keeps_story_id_and_unknown_fields():
    """`score: null`, `story_id` and fields the SDK does not name yet must survive parsing as typed models."""
    client, session = _make_client()
    alert = {
        "id": ALERT_ID,
        "monitor_id": MONITOR_ID,
        "query": "q",
        "story_id": "story:123",
        "item": {"title": "T", "url": None, "extra_item_field": "kept"},
        "score": None,
        "status": "some_future_status",
        "matched_at": "2026-10-28T11:37:00Z",
        "future_field": [{"name": "kept"}],
    }
    session.get.return_value = _mock_response(200, {"alerts": [alert], "has_more": False})

    res = client.monitor.alerts.list()

    assert res.success is True
    parsed = res.alerts[0]
    assert type(parsed).__name__ == "MonitorAlert"
    assert parsed.score is None
    assert parsed.story_id == "story:123"
    assert parsed.status == "some_future_status"
    assert parsed.model_extra == {"future_field": [{"name": "kept"}]}
    assert parsed.item.model_extra == {"extra_item_field": "kept"}


def test_monitor_pause_and_resume_patch_active_only():
    client, session = _make_client()
    session.patch.return_value = _mock_response(200, {**MONITOR_DICT, "active": False})

    paused = client.monitor.pause(MONITOR_ID)
    assert paused.success is True
    assert session.patch.call_args.args[0].endswith(f"/monitor/{MONITOR_ID}")
    assert session.patch.call_args.kwargs["json"] == {"active": False}

    client.monitor.resume(MONITOR_ID)
    assert session.patch.call_args.kwargs["json"] == {"active": True}


# The published Monitor webhook example: one delivery, signed both ways with the
# example webhook_secret from the Monitor API reference.
VECTOR_SECRET = "9f2c4e1ab37d58c06e9a1f4b2d7c3e8a5b0f6d1c9e4a7b2f8d3c6e1a0b5f9d47"
VECTOR_TS = "1793187461"
VECTOR_ID = "c41d9e02-7f6a-4b8e-a1d3-5e2f9c0b7a64:started"
VECTOR_LEGACY_SIG = "sha256=e88fbaa28f8411cb5db285344b7b56ee59cd178262402a1c1ac87823f4b5dff6"
VECTOR_STD_SIG = "v1,PQn6tlAtsYpTR6f3QuL1LyY0joYFm9FIAl7LHEnwaHo="
VECTOR_BODY = (
    '{"type":"monitor.alert","monitor_id":"8f3c2a10-5b1e-4c3a-9d2e-7a1b6c0d4e11",'
    '"alert":{"id":"c41d9e02-7f6a-4b8e-a1d3-5e2f9c0b7a64",'
    '"monitor_id":"8f3c2a10-5b1e-4c3a-9d2e-7a1b6c0d4e11",'
    '"query":"in vivo CRISPR base editing",'
    '"item":{"title":"Lipid nanoparticle delivery of adenine base editors in non-human primates",'
    '"url":"https://arxiv.org/abs/2610.31703"},"score":0.9712,"status":"started",'
    '"status_reason":null,"deepresearch_id":"94771a01-b6eb-4468-a7fb-0547c4ed0c10",'
    '"matched_at":"2026-10-28T11:37:00.412+00:00","started_at":"2026-10-28T11:37:36.208+00:00"}}'
)
VECTOR_NOW = float(VECTOR_TS)


def test_verify_monitor_webhook_accepts_published_vectors():
    std = dict(webhook_id=VECTOR_ID, now=VECTOR_NOW)
    legacy = dict(now=VECTOR_NOW)

    for body in (VECTOR_BODY, VECTOR_BODY.encode()):
        assert verify_monitor_webhook(body, VECTOR_STD_SIG, VECTOR_TS, VECTOR_SECRET, **std) is True
        assert verify_monitor_webhook(body, VECTOR_LEGACY_SIG, VECTOR_TS, VECTOR_SECRET, **legacy) is True

    assert verify_monitor_webhook(VECTOR_BODY, VECTOR_STD_SIG, VECTOR_TS, f"whsec_{VECTOR_SECRET}", **std) is True
    # During a rotation the header can list several signatures; any one may match.
    assert verify_monitor_webhook(VECTOR_BODY, f"v1,bad= {VECTOR_STD_SIG}", VECTOR_TS, VECTOR_SECRET, **std) is True

    assert verify_monitor_webhook(VECTOR_BODY + " ", VECTOR_STD_SIG, VECTOR_TS, VECTOR_SECRET, **std) is False
    assert verify_monitor_webhook(VECTOR_BODY, VECTOR_STD_SIG, VECTOR_TS, VECTOR_SECRET, webhook_id="other", now=VECTOR_NOW) is False
    assert verify_monitor_webhook(VECTOR_BODY, VECTOR_LEGACY_SIG, VECTOR_TS, VECTOR_SECRET, now=VECTOR_NOW + 301) is False
    assert verify_monitor_webhook(
        VECTOR_BODY, VECTOR_LEGACY_SIG, VECTOR_TS, VECTOR_SECRET, tolerance_seconds=None, now=VECTOR_NOW + 10_000
    ) is True

    headers = {
        "Webhook-Id": VECTOR_ID,
        "Webhook-Timestamp": VECTOR_TS,
        "Webhook-Signature": VECTOR_STD_SIG,
        "X-Valyu-Timestamp": VECTOR_TS,
        "X-Valyu-Signature": VECTOR_LEGACY_SIG,
    }
    assert verify_monitor_webhook_headers(VECTOR_BODY.encode(), headers, VECTOR_SECRET, now=VECTOR_NOW) is True
    legacy_only = {"x-valyu-timestamp": VECTOR_TS, "x-valyu-signature": VECTOR_LEGACY_SIG}
    assert verify_monitor_webhook_headers(VECTOR_BODY, legacy_only, VECTOR_SECRET, now=VECTOR_NOW) is True
    assert verify_monitor_webhook_headers(VECTOR_BODY, {}, VECTOR_SECRET, now=VECTOR_NOW) is False
    assert verify_monitor_webhook_headers(VECTOR_BODY, headers, "0" * 64, now=VECTOR_NOW) is False

    # The one-line form falls back to the Valyu signature when the Standard one fails,
    # and treats any non-string second argument as headers without raising.
    broken_std = {**headers, "Webhook-Signature": "v1,AAAA"}
    assert verify_monitor_webhook(VECTOR_BODY, broken_std, VECTOR_SECRET, now=VECTOR_NOW) is True
    assert verify_monitor_webhook(VECTOR_BODY, {1: "x", **legacy_only}, VECTOR_SECRET, now=VECTOR_NOW) is True
    assert verify_monitor_webhook(VECTOR_BODY, [("x", "y")], VECTOR_SECRET, now=VECTOR_NOW) is False


def test_verify_monitor_webhook_signs_raw_bytes_not_decoded_text():
    """A body that is not valid UTF-8 is verified over its raw bytes instead of raising."""
    body = b'{"type":"monitor.test","x":"\xff\xfe"}'
    sig = "sha256=" + hmac.new(
        VECTOR_SECRET.encode(), VECTOR_TS.encode() + b"." + body, hashlib.sha256
    ).hexdigest()

    assert verify_monitor_webhook(body, sig, VECTOR_TS, VECTOR_SECRET, now=VECTOR_NOW) is True
    assert verify_contents_webhook(body, sig, VECTOR_TS, VECTOR_SECRET) is True


@pytest.mark.parametrize(
    "payload, signature, timestamp, secret, webhook_id",
    [
        (VECTOR_BODY, None, VECTOR_TS, VECTOR_SECRET, VECTOR_ID),
        (VECTOR_BODY, VECTOR_STD_SIG, None, VECTOR_SECRET, VECTOR_ID),
        (VECTOR_BODY, VECTOR_STD_SIG, VECTOR_TS, None, VECTOR_ID),
        (None, VECTOR_STD_SIG, VECTOR_TS, VECTOR_SECRET, VECTOR_ID),
        (VECTOR_BODY, "", "", "", None),
        (VECTOR_BODY, "sha256=éé", VECTOR_TS, VECTOR_SECRET, None),
        (VECTOR_BODY, "v1,éé", VECTOR_TS, VECTOR_SECRET, VECTOR_ID),
        (VECTOR_BODY, VECTOR_STD_SIG, VECTOR_TS, VECTOR_SECRET, "id-é\ud800"),
        (VECTOR_BODY, VECTOR_LEGACY_SIG, "١٧٩٣", VECTOR_SECRET, None),
        (VECTOR_BODY, VECTOR_LEGACY_SIG, "1793187461.5", VECTOR_SECRET, None),
        (VECTOR_BODY, VECTOR_LEGACY_SIG, "nan", VECTOR_SECRET, None),
        (VECTOR_BODY, VECTOR_STD_SIG, VECTOR_TS, "not!base64", VECTOR_ID),
        (VECTOR_BODY, VECTOR_STD_SIG, VECTOR_TS, "whsec_é", VECTOR_ID),
        (VECTOR_BODY, VECTOR_LEGACY_SIG, VECTOR_TS, "secret-\ud800", None),
        ("body-\ud800", VECTOR_LEGACY_SIG, VECTOR_TS, VECTOR_SECRET, None),
        (b"\xff\xfe\xfd", VECTOR_LEGACY_SIG, VECTOR_TS, VECTOR_SECRET, None),
        (b"\xff\xfe\xfd", VECTOR_STD_SIG, VECTOR_TS, VECTOR_SECRET, VECTOR_ID),
        (VECTOR_BODY, 12345, VECTOR_TS, VECTOR_SECRET, None),
    ],
)
def test_verify_monitor_webhook_returns_false_instead_of_raising(payload, signature, timestamp, secret, webhook_id):
    """Untrusted, missing or malformed request data must return False, never raise into the receiver."""
    assert verify_monitor_webhook(
        payload, signature, timestamp, secret, webhook_id=webhook_id, tolerance_seconds=None
    ) is False
    assert verify_contents_webhook(payload, signature, timestamp, secret) is False
    headers = {"webhook-id": webhook_id, "webhook-timestamp": timestamp, "webhook-signature": signature}
    assert verify_monitor_webhook_headers(payload, headers, secret, tolerance_seconds=None) is False
    assert verify_monitor_webhook_headers(payload, None, secret) is False


def test_verify_monitor_webhook_one_line_headers():
    """1-line verify_monitor_webhook(body, headers, secret) auto-detects Standard Webhooks and legacy headers."""
    assert verify_monitor_webhook(
        VECTOR_BODY,
        {"Webhook-Id": VECTOR_ID, "Webhook-Timestamp": VECTOR_TS, "Webhook-Signature": VECTOR_STD_SIG},
        VECTOR_SECRET,
        now=VECTOR_NOW,
    ) is True
    assert verify_monitor_webhook(
        VECTOR_BODY,
        {"X-Valyu-Timestamp": VECTOR_TS, "X-Valyu-Signature": VECTOR_LEGACY_SIG},
        VECTOR_SECRET,
        now=VECTOR_NOW,
    ) is True
    assert verify_monitor_webhook(VECTOR_BODY, {}, VECTOR_SECRET, now=VECTOR_NOW) is False


def test_monitor_alert_clinical_trial_and_patent_facts_parse():
    """Clinical trial and patent alerts carry structured facts with nulls and a
    `changes` list of mixed value types; a too-strict model would fail the page."""
    from valyu.types.monitor import MonitorAlert

    base = {"id": "a1", "query": "q", "item": {"title": "T"}, "status": "alert_only", "matched_at": "2026-12-10T00:00:00Z"}
    alert = MonitorAlert.model_validate({
        **base,
        "clinical_trial": {
            "nct_id": "NCT05556512", "is_new": False, "overall_status": "COMPLETED", "phases": ["PHASE3"],
            "enrollment": None, "has_results": False,
            "changes": [{"field": "overall_status", "from": "ACTIVE_NOT_RECRUITING", "to": "COMPLETED"},
                        {"field": "enrollment", "from": 400, "to": 512}],
        },
        "patent": {"patent_uid": "US:12345678", "kind_code": "B2", "assignee": None},
    })
    assert alert.clinical_trial.nct_id == "NCT05556512"
    assert alert.clinical_trial.enrollment is None
    assert alert.clinical_trial.changes[0].from_ == "ACTIVE_NOT_RECRUITING"
    assert alert.clinical_trial.changes[1].to == 512
    assert alert.patent.kind_code == "B2"
