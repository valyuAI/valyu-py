"""
Monitor API types for Valyu SDK.

Monitors are standing queries scored against newly processed items from
academic sources (`arxiv`, `pubmed`, `biorxiv`, `medrxiv`, `chemrxiv`,
`clinicaltrials`, `patents_us`, `patents_eu`).

Response models keep fields the SDK does not name yet (``extra="allow"``), so a
newer API never loses data or fails to parse. Read an unnamed field with
``getattr(alert, "field_name", None)`` or ``alert.model_extra``.
"""

import warnings
from typing import Any, Dict, List, Literal, Optional, TypedDict, Union

from pydantic import BaseModel, ConfigDict, Field

from .rate_limit import RateLimitDetail

MonitorSource = Union[
    Literal[
        "arxiv",
        "pubmed",
        "biorxiv",
        "medrxiv",
        "chemrxiv",
        "clinicaltrials",
        "patents_us",
        "patents_eu",
        "patents",
    ],
    str,
]

# Each alias also accepts any string, so a value added to the API later still parses.
MonitorDigestEvery = Union[Literal["day", "week", "month"], str]
MonitorMode = Union[Literal["instant", "fast", "standard", "heavy", "max"], str]
MonitorAlertStatus = Union[
    Literal["alert_only", "scheduled", "starting", "started", "failed", "skipped"],
    str,
]
# Why the system paused a monitor; None while active or when you paused it yourself.
MonitorPausedReason = Union[
    Literal["spend_cap_reached", "insufficient_credits", "subscription_required"], str
]


class MonitorDigestConfig(TypedDict, total=False):
    """The ``digest`` argument of ``monitor.create()`` and ``monitor.update()``.

    Pass an object to batch matches into a digest delivered once per run;
    ``None`` (the default) delivers each match as it happens. Every key is
    optional, so ``{}`` is a daily digest at 09:00 UTC. ``days`` is 1 (Mon) to 7
    (Sun) for ``every="week"``, 1 to 28 for ``every="month"`` (default ``[1]``),
    and left out for ``every="day"``. On ``update()`` the keys you pass merge into
    the stored schedule.
    """

    every: MonitorDigestEvery
    at: str
    timezone: str
    days: Optional[List[int]]


class MonitorDeepResearchConfig(TypedDict, total=False):
    """The ``deep_research`` argument of ``monitor.create()`` and ``monitor.update()``.

    Pass an object to run a DeepResearch task on matches (one report per match,
    or one per digest run when ``digest`` is set); ``None`` (the default) turns
    research off. Every key is optional, so ``{}`` turns research on with the
    defaults. ``settings`` takes any other DeepResearch task field and replaces
    the stored settings whole; the other keys merge on ``update()``.
    """

    mode: MonitorMode
    query: Optional[str]
    settings: Dict[str, Any]


class _MonitorModel(BaseModel):
    """Base for Monitor API models: keeps fields the SDK does not name yet."""

    model_config = ConfigDict(extra="allow")


class MonitorFieldError(_MonitorModel):
    """A single field-level validation error from an RFC 9457 problem response."""

    field: str
    error: str


class MonitorDigest(_MonitorModel):
    """The ``digest`` object of a monitor as returned by the API.

    ``None`` on the monitor means each match is delivered as it happens.
    ``next_run_at`` is the next digest run (UTC ISO 8601), or ``None`` while paused.
    """

    every: MonitorDigestEvery = "day"
    at: str = "09:00"
    timezone: str = "UTC"
    days: Optional[List[int]] = None
    next_run_at: Optional[str] = None


class MonitorDeepResearch(_MonitorModel):
    """The ``deep_research`` object of a monitor as returned by the API.

    ``None`` on the monitor means research is off.
    """

    mode: MonitorMode = "standard"
    query: Optional[str] = None
    settings: Dict[str, Any] = Field(default_factory=dict)


# The field is named ``schema`` to match the API. Pydantic warns that it shadows
# the deprecated ``BaseModel.schema()`` classmethod, which is harmless here: the
# instance attribute wins and ``model_json_schema()`` is unaffected. The explicit
# ``Field()`` stops pydantic < 2.12 from taking that classmethod as the default.
with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message='Field name "schema"', category=UserWarning)

    class MonitorExtract(_MonitorModel):
        """JSON output extraction config (``extract``) on a monitor."""

        schema: Dict[str, Any] = Field()


class MonitorPricing(_MonitorModel):
    """What an active monitor is charged per UTC day for the sources it watches.
    JSON output (``extract``) is charged on top, per match."""

    daily_credits: int


class Monitor(_MonitorModel):
    """A monitor returned by the Valyu Monitor API.

    ``webhook_secret`` is only present in the response that generated it
    (create with ``webhook_url``, an update that changes ``webhook_url``, and
    ``rotate_webhook_secret``). Store it then; it is never shown again.
    ``digest`` and ``deep_research`` are each ``None`` when that feature is off.
    ``paused_reason`` is set only when the system paused the monitor because the
    key that created it reached its spend cap (``"spend_cap_reached"``) or the
    organisation ran out of credits (``"insufficient_credits"``) or, from
    1 January 2027, has no subscription plan (``"subscription_required"``). It is ``None``
    while the monitor is active and when you paused it yourself.
    """

    id: str
    name: Optional[str] = None
    query: str
    sources: Optional[List[MonitorSource]] = None
    active: bool
    webhook_url: Optional[str] = None
    pause_at: Optional[str] = None
    paused_reason: Optional[MonitorPausedReason] = None
    email_alerts: Optional[bool] = None
    email_recipients: Optional[List[str]] = None
    digest: Optional[MonitorDigest] = None
    deep_research: Optional[MonitorDeepResearch] = None
    extract: Optional[MonitorExtract] = None
    pricing: Optional[MonitorPricing] = None
    webhook_secret: Optional[str] = None
    created_at: str
    updated_at: str


class MonitorAlertItem(_MonitorModel):
    """Matched item metadata on a monitor alert."""

    title: Optional[str] = None
    url: Optional[str] = None
    authors: List[str] = Field(default_factory=list)
    published_at: Optional[str] = None
    doi: Optional[str] = None
    source: Optional[str] = None
    categories: List[str] = Field(default_factory=list)
    journal: Optional[str] = None


class MonitorFeedback(_MonitorModel):
    """Feedback submitted for a monitor alert."""

    alert_id: str
    item_title: Optional[str] = None
    is_match: bool
    feedback: Optional[str] = None
    created_at: str


class MonitorClinicalTrialChange(_MonitorModel):
    """One tracked field that changed since the trial's previous registry revision."""

    field: str
    from_: Any = Field(default=None, alias="from")
    to: Any = None

    model_config = ConfigDict(extra="allow", populate_by_name=True)


class MonitorClinicalTrial(_MonitorModel):
    """Structured facts of a ``clinicaltrials`` alert. One alert is one registry
    revision (a new registration or an update), so a study can alert more than once."""

    nct_id: Optional[str] = None
    is_new: Optional[bool] = None
    overall_status: Optional[str] = None
    phases: List[str] = Field(default_factory=list)
    study_type: Optional[str] = None
    enrollment: Optional[int] = None
    sponsor: Optional[str] = None
    first_post_date: Optional[str] = None
    primary_completion_date: Optional[str] = None
    completion_date: Optional[str] = None
    results_first_post_date: Optional[str] = None
    has_results: Optional[bool] = None
    changes: Optional[List[MonitorClinicalTrialChange]] = None
    """What changed since the previous revision: ``[]`` for a new registration or a
    routine edit, ``None`` when no earlier revision was stored yet."""


class MonitorPatent(_MonitorModel):
    """Structured facts of a ``patents_us`` / ``patents_eu`` alert."""

    patent_uid: Optional[str] = None
    patent_number: Optional[str] = None
    kind_code: Optional[str] = None
    assignee: Optional[str] = None
    filing_date: Optional[str] = None
    ipc: Optional[str] = None


class MonitorAlert(_MonitorModel):
    """An alert produced when a newly processed item matched a monitor.

    ``story_id`` groups related alerts that a source publishes under one id; it
    is ``None`` for sources that do not group alerts.
    """

    id: str
    monitor_id: Optional[str] = None
    monitor_name: Optional[str] = None
    query: str
    story_id: Optional[str] = None
    item: MonitorAlertItem
    score: Optional[float] = None
    status: MonitorAlertStatus
    status_reason: Optional[str] = None
    deepresearch_id: Optional[str] = None
    extracted: Optional[Any] = None
    clinical_trial: Optional[MonitorClinicalTrial] = None
    patent: Optional[MonitorPatent] = None
    matched_at: str
    started_at: Optional[str] = None
    feedback: Optional[MonitorFeedback] = None


class _MonitorBaseResponse(_MonitorModel):
    """Common envelope for Monitor API responses, including RFC 9457 failure details.

    ``status_code`` is the HTTP status of the API response.
    """

    success: bool
    status_code: Optional[int] = None
    error: Optional[str] = None
    code: Optional[str] = None
    hint: Optional[str] = None
    retryable: Optional[bool] = None
    request_id: Optional[str] = None
    field_errors: Optional[List[MonitorFieldError]] = None
    recovery: Optional[Dict[str, Any]] = None
    rate_limit: Optional[RateLimitDetail] = None


class MonitorResponse(_MonitorBaseResponse):
    """Response from create, get, update, pause, resume or rotate_webhook_secret."""

    monitor: Optional[Monitor] = None


class MonitorListResponse(_MonitorBaseResponse):
    """Response from listing monitors."""

    monitors: Optional[List[Monitor]] = None
    has_more: Optional[bool] = None


class MonitorDeleteResponse(_MonitorBaseResponse):
    """Response from deleting a monitor."""

    id: Optional[str] = None
    deleted: Optional[bool] = None


class MonitorWebhookTestResponse(_MonitorBaseResponse):
    """Response from testing a monitor's webhook.

    ``status_code`` is the Valyu API's HTTP status. ``receiver_status_code`` and
    ``receiver_error`` describe how your webhook receiver answered the test
    event; ``receiver_status_code`` is ``None`` when it could not be reached.
    """

    delivered: Optional[bool] = None
    receiver_status_code: Optional[int] = None
    receiver_error: Optional[str] = None


class MonitorAlertResponse(_MonitorBaseResponse):
    """Response from reading a single monitor alert."""

    alert: Optional[MonitorAlert] = None


class MonitorAlertsListResponse(_MonitorBaseResponse):
    """Response from listing monitor alerts."""

    alerts: Optional[List[MonitorAlert]] = None
    has_more: Optional[bool] = None


class MonitorFeedbackResponse(_MonitorBaseResponse):
    """Response from submitting or reading alert feedback."""

    feedback: Optional[MonitorFeedback] = None


class MonitorFeedbackListResponse(_MonitorBaseResponse):
    """Response from listing a monitor's feedback."""

    feedback: Optional[List[MonitorFeedback]] = None
    has_more: Optional[bool] = None


class MonitorFeedbackDeleteResponse(_MonitorBaseResponse):
    """Response from deleting alert feedback."""

    alert_id: Optional[str] = None
    deleted: Optional[bool] = None
