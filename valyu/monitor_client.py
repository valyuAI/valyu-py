"""
Monitor API client for Valyu SDK (`/v1/monitor`).

Every method returns a response model and never raises. A 2xx response is
always ``success=True``: if its body does not match the SDK's model (for
example a newer API added or changed a field), the data is kept as sent rather
than discarded, so a one-time ``webhook_secret`` is never lost.
"""

from typing import Any, Dict, List, Optional, Type, TypeVar, Union
from urllib.parse import quote

from pydantic import BaseModel, ValidationError

from valyu._rate_limit import (
    rate_limit_detail_from_response,
    send_with_rate_limit_retry,
)
from valyu.types.monitor import (
    Monitor,
    MonitorAlert,
    MonitorAlertResponse,
    MonitorAlertsListResponse,
    MonitorAlertStatus,
    MonitorDeepResearchConfig,
    MonitorDeleteResponse,
    MonitorDigestConfig,
    MonitorFeedback,
    MonitorFeedbackDeleteResponse,
    MonitorFeedbackListResponse,
    MonitorFeedbackResponse,
    MonitorFieldError,
    MonitorListResponse,
    MonitorResponse,
    MonitorWebhookTestResponse,
    _MonitorBaseResponse,
)

_T = TypeVar("_T", bound=_MonitorBaseResponse)
_M = TypeVar("_M", bound=BaseModel)

# Sentinel distinguishing omitted arguments from explicit `None` (JSON null).
_UNSET: Any = object()

DigestArg = Optional[Union[MonitorDigestConfig, Dict[str, Any]]]
DeepResearchArg = Optional[Union[MonitorDeepResearchConfig, Dict[str, Any]]]


def _json_object(response: Any) -> Optional[Dict[str, Any]]:
    """The response body as a dict, or ``None`` when it is not a JSON object."""
    try:
        data = response.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _parse(model_cls: Type[_M], data: Any) -> Optional[_M]:
    """Validate ``data`` as ``model_cls``, keeping it unvalidated if it does not fit.

    A field that changed type in a newer API must not turn a successful call
    into a failure, so on a validation error every key is kept as sent.
    """
    if not isinstance(data, dict):
        return None
    try:
        return model_cls.model_validate(data)
    except ValidationError:
        return model_cls.model_construct(**data)


def _parse_list(model_cls: Type[_M], items: Any) -> List[_M]:
    if not isinstance(items, list):
        return []
    parsed = (_parse(model_cls, item) for item in items)
    return [item for item in parsed if item is not None]


def _str_or_none(value: Any) -> Optional[str]:
    return value if isinstance(value, str) else None


def _failure(response_cls: Type[_T], response: Any) -> _T:
    """Build an RFC 9457 failure response from a non-2xx requests.Response."""
    data = _json_object(response) or {}
    status_code = getattr(response, "status_code", None)

    text = (
        data.get("detail")
        or data.get("message")
        or data.get("error")
        or f"HTTP {status_code}"
    )
    hint = _str_or_none(data.get("hint"))
    if hint:
        text = f"{text.rstrip()}{' ' if text.rstrip().endswith(('.', '!', '?')) else '. '}{hint}"

    field_errors = None
    raw_field_errors = data.get("field_errors")
    if isinstance(raw_field_errors, list):
        field_errors = [
            MonitorFieldError(field=str(fe["field"]), error=str(fe["error"]))
            for fe in raw_field_errors
            if isinstance(fe, dict) and "field" in fe and "error" in fe
        ]

    headers = getattr(response, "headers", None) or {}
    request_id = _str_or_none(data.get("instance")) or _str_or_none(headers.get("x-valyu-tx-id"))

    rate_limit = None
    if status_code == 429:
        try:
            rate_limit = rate_limit_detail_from_response(data, headers)
        except Exception:
            rate_limit = None

    retryable = data.get("retryable")
    recovery = data.get("recovery")
    return response_cls(
        success=False,
        status_code=status_code,
        error=str(text),
        code=_str_or_none(data.get("code")),
        hint=hint,
        retryable=retryable if isinstance(retryable, bool) else None,
        request_id=request_id,
        field_errors=field_errors,
        recovery=recovery if isinstance(recovery, dict) else None,
        rate_limit=rate_limit,
    )


def _exception_failure(response_cls: Type[_T], exc: BaseException) -> _T:
    return response_cls(success=False, error=str(exc) or type(exc).__name__)


def _not_json_failure(response_cls: Type[_T], response: Any) -> _T:
    return response_cls(
        success=False,
        status_code=response.status_code,
        error=f"HTTP {response.status_code} response body is not a JSON object",
    )


def _build_monitor_payload(**fields: Any) -> Dict[str, Any]:
    """Only the arguments the caller passed; an explicit ``None`` is sent as JSON null."""
    return {key: value for key, value in fields.items() if value is not _UNSET}


class MonitorAlertsClient:
    """Monitor alerts sub-client (``valyu.monitor.alerts``)."""

    def __init__(self, parent: Any):
        self._parent = parent
        self._base_url = parent.base_url
        self._session = parent._session

    def list(
        self,
        *,
        monitor_id: Optional[str] = None,
        status: Optional[MonitorAlertStatus] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
    ) -> MonitorAlertsListResponse:
        """List matched items, newest first (``GET /v1/monitor/alerts``)."""
        params = {
            key: value
            for key, value in {
                "monitor_id": monitor_id,
                "status": status,
                "since": since,
                "until": until,
                "limit": limit,
                "offset": offset,
            }.items()
            if value is not None
        }
        try:
            response = self._session.get(
                f"{self._base_url}/monitor/alerts",
                params=params,
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorAlertsListResponse, e)
        if not response.ok:
            return _failure(MonitorAlertsListResponse, response)

        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorAlertsListResponse, response)
        return MonitorAlertsListResponse(
            success=True,
            status_code=response.status_code,
            alerts=_parse_list(MonitorAlert, data.get("alerts")),
            has_more=data.get("has_more") if isinstance(data.get("has_more"), bool) else None,
        )

    def get(self, alert_id: str) -> MonitorAlertResponse:
        """Read a single alert (``GET /v1/monitor/alerts/{alert_id}``)."""
        try:
            response = self._session.get(
                f"{self._base_url}/monitor/alerts/{quote(alert_id, safe='')}",
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorAlertResponse, e)
        if not response.ok:
            return _failure(MonitorAlertResponse, response)

        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorAlertResponse, response)
        return MonitorAlertResponse(
            success=True,
            status_code=response.status_code,
            alert=_parse(MonitorAlert, data),
        )


class MonitorFeedbackClient:
    """Monitor alert feedback sub-client (``valyu.monitor.feedback``)."""

    def __init__(self, parent: Any):
        self._parent = parent
        self._base_url = parent.base_url
        self._session = parent._session

    def submit(
        self,
        alert_id: str,
        *,
        is_match: bool,
        feedback: Any = _UNSET,
    ) -> MonitorFeedbackResponse:
        """Submit or replace feedback on an alert (``POST /v1/monitor/alerts/{alert_id}/feedback``)."""
        body = _build_monitor_payload(is_match=is_match, feedback=feedback)
        try:
            response = self._session.post(
                f"{self._base_url}/monitor/alerts/{quote(alert_id, safe='')}/feedback",
                json=body,
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorFeedbackResponse, e)
        if not response.ok:
            return _failure(MonitorFeedbackResponse, response)

        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorFeedbackResponse, response)
        return MonitorFeedbackResponse(
            success=True,
            status_code=response.status_code,
            feedback=_parse(MonitorFeedback, data),
        )

    def get(self, alert_id: str) -> MonitorFeedbackResponse:
        """Read feedback for an alert (``GET /v1/monitor/alerts/{alert_id}/feedback``).

        ``feedback`` is ``None`` when the alert has none.
        """
        try:
            response = self._session.get(
                f"{self._base_url}/monitor/alerts/{quote(alert_id, safe='')}/feedback",
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorFeedbackResponse, e)
        if not response.ok:
            return _failure(MonitorFeedbackResponse, response)

        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorFeedbackResponse, response)
        return MonitorFeedbackResponse(
            success=True,
            status_code=response.status_code,
            feedback=_parse(MonitorFeedback, data.get("feedback")),
        )

    def delete(self, alert_id: str) -> MonitorFeedbackDeleteResponse:
        """Remove feedback for an alert (``DELETE /v1/monitor/alerts/{alert_id}/feedback``)."""
        try:
            response = self._session.delete(
                f"{self._base_url}/monitor/alerts/{quote(alert_id, safe='')}/feedback",
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorFeedbackDeleteResponse, e)
        if not response.ok:
            return _failure(MonitorFeedbackDeleteResponse, response)

        data = _json_object(response) or {}
        return MonitorFeedbackDeleteResponse(
            success=True,
            status_code=response.status_code,
            alert_id=_str_or_none(data.get("alert_id")),
            deleted=data.get("deleted") if isinstance(data.get("deleted"), bool) else None,
        )

    def list(
        self,
        monitor_id: str,
        *,
        limit: Optional[int] = None,
    ) -> MonitorFeedbackListResponse:
        """List a monitor's feedback, newest first (``GET /v1/monitor/{monitor_id}/feedback``)."""
        params: Dict[str, Any] = {} if limit is None else {"limit": limit}
        try:
            response = self._session.get(
                f"{self._base_url}/monitor/{quote(monitor_id, safe='')}/feedback",
                params=params,
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorFeedbackListResponse, e)
        if not response.ok:
            return _failure(MonitorFeedbackListResponse, response)

        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorFeedbackListResponse, response)
        return MonitorFeedbackListResponse(
            success=True,
            status_code=response.status_code,
            feedback=_parse_list(MonitorFeedback, data.get("feedback")),
            has_more=data.get("has_more") if isinstance(data.get("has_more"), bool) else None,
        )


class MonitorClient:
    """Monitor API client (``valyu.monitor``)."""

    def __init__(self, parent: Any):
        self._parent = parent
        self._base_url = parent.base_url
        self._session = parent._session
        self.alerts = MonitorAlertsClient(parent)
        self.feedback = MonitorFeedbackClient(parent)

    def _monitor_response(self, response: Any) -> MonitorResponse:
        """Turn a create, get, update or rotate response into a ``MonitorResponse``."""
        if not response.ok:
            return _failure(MonitorResponse, response)
        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorResponse, response)
        return MonitorResponse(
            success=True,
            status_code=response.status_code,
            monitor=_parse(Monitor, data),
        )

    def create(
        self,
        query: str,
        *,
        name: Any = _UNSET,
        sources: Any = _UNSET,
        active: Any = _UNSET,
        webhook_url: Any = _UNSET,
        pause_at: Any = _UNSET,
        email_alerts: Any = _UNSET,
        email_recipients: Any = _UNSET,
        digest: DigestArg = _UNSET,
        deep_research: DeepResearchArg = _UNSET,
        extract: Any = _UNSET,
    ) -> MonitorResponse:
        """Create a monitor (``POST /v1/monitor``).

        The response carries ``webhook_secret`` when ``webhook_url`` is set; it is only
        returned once, so store it.

        A monitor has three independent features, each off by default:

        - ``digest``: when you hear about matches. Off delivers each match as it
          happens; ``{"every": "day", "at": "09:00", "timezone": "Europe/London"}``
          batches them into a digest (``{}`` is daily at 09:00 UTC).
        - ``deep_research``: ``{"mode": "fast"}`` runs a DeepResearch task per match,
          or per digest run when ``digest`` is set. ``{}`` turns it on with defaults.
        - ``extract``: ``{"schema": {...}}`` (a JSON Schema) for structured JSON per
          match. Not with ``deep_research`` or ``digest``.

        ``email_alerts=True`` emails each match, or one digest email per run when
        ``digest`` is set and research is off.

        Any API key can create a monitor, including a budget-capped one; the
        monitor's charges count against the cap of the key that created it. A 402
        with ``code`` ``"spend_cap_reached"`` (raise the key's spend cap) or
        ``"insufficient_credits"`` (top up) means today's charge cannot be paid.

        Monitor is available on every plan until 1 January 2027, billed in credits;
        from then it needs a subscription plan, and an organisation without one gets
        a 403 ``"subscription_required"`` with ``recovery["upgrade_url"]``.
        """
        payload = _build_monitor_payload(
            query=query,
            name=name,
            sources=sources,
            active=active,
            webhook_url=webhook_url,
            pause_at=pause_at,
            email_alerts=email_alerts,
            email_recipients=email_recipients,
            digest=digest,
            deep_research=deep_research,
            extract=extract,
        )
        try:
            response = send_with_rate_limit_retry(
                lambda: self._session.post(
                    f"{self._base_url}/monitor",
                    json=payload,
                    timeout=self._parent._timeout,
                ),
                max_retries=self._parent._max_rate_limit_retries,
            )
        except Exception as e:
            return _exception_failure(MonitorResponse, e)
        return self._monitor_response(response)

    def list(
        self,
        *,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
    ) -> MonitorListResponse:
        """List your organization's monitors, newest first (``GET /v1/monitor``)."""
        params = {
            key: value
            for key, value in {"limit": limit, "offset": offset}.items()
            if value is not None
        }
        try:
            response = self._session.get(
                f"{self._base_url}/monitor",
                params=params,
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorListResponse, e)
        if not response.ok:
            return _failure(MonitorListResponse, response)

        data = _json_object(response)
        if data is None:
            return _not_json_failure(MonitorListResponse, response)
        return MonitorListResponse(
            success=True,
            status_code=response.status_code,
            monitors=_parse_list(Monitor, data.get("monitors")),
            has_more=data.get("has_more") if isinstance(data.get("has_more"), bool) else None,
        )

    def get(self, monitor_id: str) -> MonitorResponse:
        """Read one monitor (``GET /v1/monitor/{monitor_id}``)."""
        try:
            response = self._session.get(
                f"{self._base_url}/monitor/{quote(monitor_id, safe='')}",
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorResponse, e)
        return self._monitor_response(response)

    def update(
        self,
        monitor_id: str,
        *,
        query: Any = _UNSET,
        name: Any = _UNSET,
        sources: Any = _UNSET,
        active: Any = _UNSET,
        webhook_url: Any = _UNSET,
        pause_at: Any = _UNSET,
        email_alerts: Any = _UNSET,
        email_recipients: Any = _UNSET,
        digest: DigestArg = _UNSET,
        deep_research: DeepResearchArg = _UNSET,
        extract: Any = _UNSET,
    ) -> MonitorResponse:
        """Update a monitor (``PATCH /v1/monitor/{monitor_id}``).

        Only arguments passed are sent; pass ``None`` explicitly to clear nullable fields.
        ``digest=None`` delivers each match as it happens again and
        ``deep_research=None`` turns research off; an object turns the feature on and
        merges its keys into the stored ones (``deep_research.settings`` is replaced
        whole). Changing ``webhook_url`` to a different URL returns a new
        ``webhook_secret`` once.
        """
        payload = _build_monitor_payload(
            query=query,
            name=name,
            sources=sources,
            active=active,
            webhook_url=webhook_url,
            pause_at=pause_at,
            email_alerts=email_alerts,
            email_recipients=email_recipients,
            digest=digest,
            deep_research=deep_research,
            extract=extract,
        )
        try:
            response = self._session.patch(
                f"{self._base_url}/monitor/{quote(monitor_id, safe='')}",
                json=payload,
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorResponse, e)
        return self._monitor_response(response)

    def pause(self, monitor_id: str) -> MonitorResponse:
        """Pause a monitor without deleting it (``update(monitor_id, active=False)``).

        Its waiting alerts become ``skipped``; it keeps its query and past alerts.
        """
        return self.update(monitor_id, active=False)

    def resume(self, monitor_id: str) -> MonitorResponse:
        """Resume a paused monitor (``update(monitor_id, active=True)``).

        Returns a 402 with ``code`` ``"spend_cap_reached"`` or ``"insufficient_credits"``
        when the creating key's spend cap or the organisation's balance cannot pay
        today's charge: raise the key's spend cap or top up, then resume again. From
        1 January 2027 an organisation without a subscription plan gets a 403
        ``"subscription_required"`` with ``recovery["upgrade_url"]``.
        """
        return self.update(monitor_id, active=True)

    def delete(self, monitor_id: str) -> MonitorDeleteResponse:
        """Delete a monitor (``DELETE /v1/monitor/{monitor_id}``)."""
        try:
            response = self._session.delete(
                f"{self._base_url}/monitor/{quote(monitor_id, safe='')}",
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorDeleteResponse, e)
        if not response.ok:
            return _failure(MonitorDeleteResponse, response)

        data = _json_object(response) or {}
        return MonitorDeleteResponse(
            success=True,
            status_code=response.status_code,
            id=_str_or_none(data.get("id")),
            deleted=data.get("deleted") if isinstance(data.get("deleted"), bool) else None,
        )

    def test_webhook(self, monitor_id: str) -> MonitorWebhookTestResponse:
        """Send one signed ``monitor.test`` event to the monitor's webhook.

        ``delivered``, ``receiver_status_code`` and ``receiver_error`` describe how
        your receiver answered; ``status_code`` is the Valyu API's own HTTP status.
        """
        try:
            response = self._session.post(
                f"{self._base_url}/monitor/{quote(monitor_id, safe='')}/webhook/test",
                json={},
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorWebhookTestResponse, e)
        if not response.ok:
            return _failure(MonitorWebhookTestResponse, response)

        data = _json_object(response) or {}
        receiver_status = data.get("status_code")
        return MonitorWebhookTestResponse(
            success=True,
            status_code=response.status_code,
            delivered=data.get("delivered") if isinstance(data.get("delivered"), bool) else None,
            receiver_status_code=(
                receiver_status
                if isinstance(receiver_status, int) and not isinstance(receiver_status, bool)
                else None
            ),
            receiver_error=_str_or_none(data.get("error")),
        )

    def rotate_webhook_secret(self, monitor_id: str) -> MonitorResponse:
        """Rotate the monitor's webhook signing secret.

        The new ``webhook_secret`` is returned once, in ``monitor.webhook_secret``.
        """
        try:
            response = self._session.post(
                f"{self._base_url}/monitor/{quote(monitor_id, safe='')}/webhook/rotate",
                json={},
                timeout=self._parent._timeout,
            )
        except Exception as e:
            return _exception_failure(MonitorResponse, e)
        return self._monitor_response(response)
