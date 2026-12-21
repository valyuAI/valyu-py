"""
DeepResearch Client for Valyu SDK
"""

import base64
import math
import os
import time
import warnings
import random
from collections import OrderedDict
from email.utils import parsedate_to_datetime
import requests
from pydantic import ValidationError
from typing import Optional, List, Literal, Union, Dict, Any, Callable, Tuple
from valyu._errors import error_message as _error_message
from valyu._rate_limit import rate_limit_detail_from_response, send_with_rate_limit_retry
from valyu.exceptions import RateLimitError
from valyu.types.files import FileReference
from valyu.types.deepresearch import (
    AlertEmailConfig,
    DeepResearchMode,
    DeepResearchStatus,
    CoverArt,
    FileAttachment,
    MCPServerConfig,
    Deliverable,
    SearchConfig,
    HitlConfig,
    Interaction,
    DeepResearchTools,
    DeepResearchCreateResponse,
    DeepResearchStatusResponse,
    DeepResearchListResponse,
    DeepResearchUpdateResponse,
    DeepResearchCancelResponse,
    DeepResearchDeleteResponse,
    DeepResearchTogglePublicResponse,
    DeepResearchRespondResponse,
    DeepResearchEditFocus,
    DeepResearchEditTarget,
    DeepResearchEditResponse,
    DeepResearchEditListResponse,
    DeepResearchVersionListResponse,
    DeepResearchVersionRestoreResponse,
)


# Hard cap enforced by the create endpoint: the combined character length of
# research_strategy (or its legacy alias strategy) and report_format must not
# exceed this. The server rejects anything strictly greater with an HTTP 400,
# so exactly this value still passes.
MAX_STRATEGY_REPORT_FORMAT_COMBINED_LENGTH = 15000


# HTTP status codes that indicate a transient gateway/server/rate-limit
# condition rather than a definitive answer about the task. The status
# endpoint is idempotent and meant to be polled, so these are retried.
_TRANSIENT_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})

# Polling cadence for wait() and stream() when the caller does not set one.
# A server Retry-After hint replaces the default, clamped to these bounds; an
# interval the caller passes explicitly always wins over the hint.
_DEFAULT_POLL_INTERVAL = 5
_MIN_POLL_INTERVAL = 1
_MAX_POLL_INTERVAL = 30

# Tasks whose last status response (and ETag) is kept for conditional polling.
# Least recently polled tasks are evicted first.
_POLL_CACHE_SIZE = 128


def _parse_retry_after(value: Optional[str]) -> Optional[float]:
    """Parse a Retry-After header (delta-seconds or HTTP-date) into seconds."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def _next_poll_interval(
    user_interval: Optional[float], retry_after: Optional[float]
) -> float:
    """Seconds to wait before the next poll."""
    if user_interval is not None:
        return user_interval
    if retry_after is None:
        return _DEFAULT_POLL_INTERVAL
    return min(max(retry_after, _MIN_POLL_INTERVAL), _MAX_POLL_INTERVAL)


_MAX_FILE_CONTEXT_CHARS = 50000
_MAX_TOTAL_FILE_CONTEXT_CHARS = 100000


def _validate_ultrasearch(tools: Any) -> Optional[str]:
    """Check ``tools.ultrasearch``: a boolean, or an object with only a positive ``max_usd``."""
    if tools is None:
        return None
    value = (
        tools.get("ultrasearch")
        if isinstance(tools, dict)
        else getattr(tools, "ultrasearch", None)
    )
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, dict):
        config: Dict[str, Any] = value
    elif hasattr(value, "model_dump"):
        config = value.model_dump(exclude_none=True)
    else:
        return "tools.ultrasearch must be a boolean or an object with max_usd"
    unknown = sorted(set(config) - {"max_usd"})
    if unknown:
        return f"tools.ultrasearch has unknown field(s): {', '.join(unknown)}"
    max_usd = config.get("max_usd")
    if (
        isinstance(max_usd, bool)
        or not isinstance(max_usd, (int, float))
        or not math.isfinite(max_usd)
        or max_usd <= 0
    ):
        return "tools.ultrasearch.max_usd must be a finite number greater than 0"
    return None


def _validate_file_contexts(files: Optional[List[Any]]) -> Optional[str]:
    """Check files[].context against the per-file and combined limits.

    Returns an error message, or None when the contexts are within limits.
    """
    if not files:
        return None
    total = 0
    for i, f in enumerate(files):
        ctx = (
            f.context
            if isinstance(f, (FileAttachment, FileReference))
            else (f.get("context") if isinstance(f, dict) else None)
        )
        if not ctx:
            continue
        if len(ctx) > _MAX_FILE_CONTEXT_CHARS:
            return f"files[{i}].context exceeds 50,000 character limit ({len(ctx)} characters)"
        total += len(ctx)
    if total > _MAX_TOTAL_FILE_CONTEXT_CHARS:
        return f"files[].context combined length exceeds 100,000 character limit ({total} characters)"
    return None


def _parse_create_response(data: Dict[str, Any]) -> DeepResearchCreateResponse:
    """
    Build the response for a successful (2xx) create.

    The task exists and is billed by now, so its ID must reach the caller even
    if another field doesn't match this SDK's model: such fields are dropped
    rather than turning the whole response into a failure the caller would
    retry (and pay for twice).
    """
    data.pop("success", None)
    try:
        return DeepResearchCreateResponse(success=True, **data)
    except ValidationError as e:
        invalid = {err["loc"][0] for err in e.errors() if err["loc"]}
        valid = {k: v for k, v in data.items() if k not in invalid}
        return DeepResearchCreateResponse(success=True, **valid)


def _build_cover_art(cover_art) -> Dict[str, Any]:
    """
    Build the ``cover_art`` request object.

    Accepts a ``CoverArt`` or dict (sent as given), raw image ``bytes``, or a
    file path (``str`` or ``os.PathLike``) which is read and base64-encoded.
    """
    if isinstance(cover_art, CoverArt):
        return cover_art.model_dump(by_alias=True, exclude_none=True)
    if isinstance(cover_art, dict):
        return cover_art
    if isinstance(cover_art, (bytes, bytearray)):
        raw, filename = bytes(cover_art), None
    elif isinstance(cover_art, (str, os.PathLike)):
        path = os.fspath(cover_art)
        with open(path, "rb") as f:
            raw = f.read()
        filename = os.path.basename(path)
    else:
        raise TypeError(
            "cover_art must be a CoverArt, dict, bytes, or a file path"
        )
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        media_type = "image/png"
    elif raw[:3] == b"\xff\xd8\xff":
        media_type = "image/jpeg"
    else:
        raise ValueError("cover_art must be a PNG or JPEG image")
    art: Dict[str, Any] = {
        "kind": "image",
        "data": base64.b64encode(raw).decode("ascii"),
        "mediaType": media_type,
    }
    if filename:
        art["filename"] = filename
    return art


class DeepResearchClient:
    """DeepResearch API client."""

    def __init__(self, parent):
        """Initialize with parent Valyu client."""
        self._parent = parent
        self._base_url = parent.base_url
        self._headers = parent.headers
        self._session = parent._session
        self._max_rate_limit_retries = getattr(parent, "_max_rate_limit_retries", 2)
        # task_id -> (ETag or None, last status response), for conditional polling
        self._poll_cache: "OrderedDict[str, Tuple[Optional[str], DeepResearchStatusResponse]]" = OrderedDict()

    @staticmethod
    def _build_shared_fields(
        search=None,
        urls=None,
        files=None,
        deliverables=None,
        mcp_servers=None,
        previous_reports=None,
        webhook_url=None,
        alert_email=None,
        brand_collection_id=None,
        cover_art=None,
        metadata=None,
        hitl=None,
        tools=None,
        code_execution=None,
        skills=None,
    ) -> Dict[str, Any]:
        """
        Build the request fields that are valid for both freeform and workflow runs.

        Workflow templates supply the freeform fields (prompt, strategy, report
        format) but everything below is a per-run concern, so a workflow run
        accepts the same values a freeform run does. Request-body values win
        over the template server-side, except `tools`, which is merged.
        """
        fields: Dict[str, Any] = {}

        if tools is not None:
            fields["tools"] = (
                tools if isinstance(tools, dict) else tools.model_dump(exclude_none=True)
            )
        elif code_execution is not None:
            # Backward compatibility: top-level code_execution (deprecated)
            fields["code_execution"] = code_execution

        if search:
            fields["search"] = (
                search.model_dump(exclude_none=True)
                if isinstance(search, SearchConfig)
                else search
            )
        if urls:
            fields["urls"] = urls
        if files:
            fields["files"] = [
                (
                    f.model_dump(by_alias=True, exclude_none=True)
                    if isinstance(f, (FileAttachment, FileReference))
                    else f
                )
                for f in files
            ]
        if deliverables:
            fields["deliverables"] = [
                d.model_dump(exclude_none=True, by_alias=True) if isinstance(d, Deliverable) else d
                for d in deliverables
            ]
        if mcp_servers:
            fields["mcp_servers"] = [
                s.model_dump(exclude_none=True) if isinstance(s, MCPServerConfig) else s
                for s in mcp_servers
            ]
        if previous_reports:
            fields["previous_reports"] = previous_reports
        if webhook_url:
            fields["webhook_url"] = webhook_url
        if alert_email is not None:
            if isinstance(alert_email, AlertEmailConfig):
                fields["alert_email"] = alert_email.model_dump(exclude_none=True)
            else:
                fields["alert_email"] = alert_email
        if brand_collection_id:
            fields["brand_collection_id"] = brand_collection_id
        if cover_art is not None:
            fields["cover_art"] = _build_cover_art(cover_art)
        if metadata:
            fields["metadata"] = metadata
        if skills:
            fields["skills"] = list(skills)
        if hitl is not None:
            fields["hitl"] = (
                hitl.model_dump(exclude_none=True)
                if isinstance(hitl, HitlConfig)
                else hitl
            )

        return fields

    def create(
        self,
        query: Optional[str] = None,
        input: Optional[str] = None,
        mode: Optional[DeepResearchMode] = None,
        model: Optional[DeepResearchMode] = None,
        output_formats: Optional[
            List[Union[Literal["markdown", "pdf", "toon"], Dict[str, Any]]]
        ] = None,
        strategy: Optional[str] = None,
        research_strategy: Optional[str] = None,
        report_format: Optional[str] = None,
        search: Optional[Union[SearchConfig, Dict[str, Any]]] = None,
        urls: Optional[List[str]] = None,
        files: Optional[List[Union[FileAttachment, FileReference, Dict[str, Any]]]] = None,
        deliverables: Optional[List[Union[str, Deliverable, Dict[str, Any]]]] = None,
        mcp_servers: Optional[List[Union[MCPServerConfig, Dict[str, Any]]]] = None,
        code_execution: Optional[bool] = None,
        tools: Optional[Union["DeepResearchTools", Dict[str, Any]]] = None,
        previous_reports: Optional[List[str]] = None,
        webhook_url: Optional[str] = None,
        alert_email: Optional[Union[str, "AlertEmailConfig", Dict[str, str]]] = None,
        brand_collection_id: Optional[str] = None,
        cover_art: Optional[Union[CoverArt, Dict[str, Any], bytes, str, "os.PathLike[str]"]] = None,
        hitl: Optional[Union[HitlConfig, Dict[str, bool]]] = None,
        metadata: Optional[Dict[str, Union[str, int, bool]]] = None,
        skills: Optional[List[str]] = None,
        workflow_id: Optional[str] = None,
        workflow_params: Optional[Dict[str, Any]] = None,
        workflow_version: Optional[int] = None,
    ) -> DeepResearchCreateResponse:
        """
        Create a new deep research task.

        Args:
            query: Research query or task description (preferred)
            input: Research query or task description (deprecated, use query instead)
            mode: Research mode - "instant", "fast", "standard" (default), "heavy", or "max".
                  "instant" is the quickest and lowest-cost mode, typically finishing in
                  under 30 seconds; it does not support hitl checkpoints. Preferred over model parameter.
            model: Deprecated. Use 'mode' instead. Research mode - "instant", "fast",
                  "standard" (default), "heavy" or "max"
            output_formats: Output formats - ["markdown"], ["markdown", "pdf"], or a JSON schema object.
                           When using a JSON schema, the output will be structured JSON instead of markdown.
                           Cannot mix JSON schema with markdown/pdf - use one or the other.
            strategy: Natural language strategy for the research (deprecated, use research_strategy instead).
                Counts toward the combined research_strategy/report_format length cap below.
            research_strategy: Natural language strategy to guide the research phase (methodology, focus areas, depth).
                Combined character length of research_strategy (or its legacy alias strategy) and report_format
                must not exceed 15,000 characters; exceeding this returns a 400-equivalent error.
            report_format: Natural language instructions for the output format (structure, tone, length, style).
                Has highest priority — overrides default formatting.
                Combined character length of research_strategy (or its legacy alias strategy) and report_format
                must not exceed 15,000 characters; exceeding this returns a 400-equivalent error.
            search: Search configuration (type, sources, dates, category).
                   Can be a SearchConfig object or dict with search parameters:
                   - search_type: "all" (default), "web", or "proprietary"
                   - included_sources: List of source types to include ("web", "academic", "finance",
                     "patent", "transportation", "politics", "legal")
                   - excluded_sources: List of source types to exclude
                   - start_date: Start date filter in ISO format (YYYY-MM-DD), e.g., "2024-01-01"
                   - end_date: End date filter in ISO format (YYYY-MM-DD), e.g., "2024-12-31"
                   - historical_cache: When True and a date range is set, searches return the
                     newest cached snapshot inside the range instead of the latest crawl.
                     Locked for the whole research run — the agent cannot toggle it mid-research.
                   - category: Category filter for results
            urls: URLs to extract and analyze
            files: File attachments (PDFs, images). Each item is an upload (`FileAttachment`, or a dict
                   with `data`, `filename`, `mediaType`, and optional `context` and `metadata`) or a file
                   of the library (`FileReference`, or `{"file_id": "file_...", "context": "..."}`), not both.
                   An upload with `metadata` is also kept in the library with that metadata.
            deliverables: Additional file outputs to generate (CSV, Excel, PowerPoint, Word, PDF, HTML, JSON). Max 10.
                         Can be simple strings or Deliverable objects with detailed configuration.
            mcp_servers: MCP server configurations for custom tools
            code_execution: Enable/disable code execution (deprecated, use tools parameter instead)
            tools: Tools configuration. Controls which optional tools the research agent can use.
                  Available tools: code_execution, screenshots, browser_use, ultrasearch.
                  Each tool accepts a boolean or an object with `enabled` (bool) and `max_calls` (int).
                  max_calls can only lower the system default, not raise it.
                  System defaults: browser_use=5, screenshots=15, code_execution=10.
                  If both tools and code_execution are provided, tools takes precedence.
                  ultrasearch accepts True (default spend cap) or {"max_usd": 2.0} to set the
                  cap in USD. It is available in "heavy" and "max" modes only. Ultrasearch
                  charges appear as ordinary lines in cost_breakdown. It cannot run on a
                  backtest task (search with reference_date, or historical_cache with end_date).
            previous_reports: Previous report IDs for context (max 3)
            webhook_url: HTTPS webhook URL for completion notification
            alert_email: Email for completion alerts. Can be a string (email address) or
                        a dict/AlertEmailConfig with 'email' and optional 'custom_url'.
                        custom_url must contain {id} which is replaced with the task ID.
            brand_collection_id: Brand collection (kit) ID to apply to the report and
                deliverables. Pass "none" to opt out of your organization's default kit.
            cover_art: Cover art for this report, replacing the kit's cover art on the
                report PDF and PDF deliverable (works without a kit). Pass a ``CoverArt``
                or dict (``{"kind": "image", "data": <base64>, "mediaType": "image/jpeg",
                "filename": "cover.jpg"}``, or ``{"url": "https://..."}``), raw image
                ``bytes``, or a file path, which is read and base64-encoded. PNG or JPEG,
                at most 2 MB, 800 px or more on the short side. An unusable picture does
                not fail the task; ``warnings`` then includes ``cover_art_not_used``.
            hitl: Human-in-the-loop configuration. Enable checkpoints that pause execution
                at key decision points. Available checkpoints:
                - planning_questions: Clarifying questions before research
                - plan_review: Review the research plan
                - source_review: Filter sources by domain after research
                - outline_review: Review the report outline
                Not available for batch requests or in "instant" mode.
            metadata: Custom metadata (key-value pairs)
            skills: Optional list of skill names to enable for the task (for example ["forecasting"]). Sent only when given.
            workflow_id: Slug of a workflow to run (see client.workflows.list()).
                        The workflow's template supplies the prompt, strategy,
                        report format, deliverables, and mode. Mutually exclusive
                        with query/input/research_strategy/report_format.
                        Every other parameter on this method still applies to a
                        workflow run, and a value passed here overrides the
                        template's — except tools, which is merged with it.
            workflow_params: Values for the workflow's variables. Keys must match
                        the workflow's declared variables; read them from
                        client.workflows.get(slug).workflow.variables, since they
                        differ per workflow.
            workflow_version: Specific workflow version to run (defaults to current)

        Returns:
            DeepResearchCreateResponse with task ID and status
        """
        if model is not None:
            warnings.warn(
                '"model" is deprecated. Use "mode" instead.',
                DeprecationWarning,
                stacklevel=2,
            )
        if mode == "lite" or model == "lite":
            warnings.warn(
                'mode "lite" is deprecated and is sent as "standard". '
                'Use "standard" or "fast" instead.',
                DeprecationWarning,
                stacklevel=2,
            )

        try:
            ultrasearch_error = _validate_ultrasearch(tools)
            if ultrasearch_error:
                return DeepResearchCreateResponse(success=False, error=ultrasearch_error)

            # Client-side guard mirroring the server's hard cap so callers get
            # an identical error without a round-trip. The server reads
            # research_strategy ?? strategy, so mirror that precedence here and
            # reuse the API's exact 400 message.
            effective_strategy = (
                research_strategy if research_strategy is not None else strategy
            )
            combined_strategy_format_length = len(effective_strategy or "") + len(
                report_format or ""
            )
            if (
                combined_strategy_format_length
                > MAX_STRATEGY_REPORT_FORMAT_COMBINED_LENGTH
            ):
                return DeepResearchCreateResponse(
                    success=False,
                    error=f"research_strategy and report_format combined length ({combined_strategy_format_length}) exceeds 15,000 character limit",
                )

            # Determine which field to use (prefer query over input)
            research_query = query if query else input

            # Workflow runs: the template supplies the freeform fields
            if workflow_id:
                if research_query or strategy or research_strategy or report_format:
                    return DeepResearchCreateResponse(
                        success=False,
                        error="workflow_id is mutually exclusive with query/input/research_strategy/report_format - the workflow template supplies those fields",
                    )
                files_error = _validate_file_contexts(files)
                if files_error:
                    return DeepResearchCreateResponse(success=False, error=files_error)

                payload: Dict[str, Any] = {"workflow_id": workflow_id}
                if workflow_params is not None:
                    payload["workflow_params"] = workflow_params
                if workflow_version is not None:
                    payload["workflow_version"] = workflow_version
                # Only send mode/output_formats when explicitly set so the
                # workflow's recommended defaults apply otherwise
                explicit_mode = mode if mode is not None else model
                if explicit_mode is not None:
                    payload["mode"] = (
                        "standard" if explicit_mode == "lite" else explicit_mode
                    )
                if output_formats:
                    payload["output_formats"] = output_formats

                # Per-run options are as valid on a workflow run as on a
                # freeform one — the template only supplies the freeform fields.
                payload.update(
                    self._build_shared_fields(
                        search=search,
                        urls=urls,
                        files=files,
                        deliverables=deliverables,
                        mcp_servers=mcp_servers,
                        previous_reports=previous_reports,
                        webhook_url=webhook_url,
                        alert_email=alert_email,
                        brand_collection_id=brand_collection_id,
                        cover_art=cover_art,
                        metadata=metadata,
                        hitl=hitl,
                        tools=tools,
                        code_execution=code_execution,
                        skills=skills,
                    )
                )

                # A 429 here means the task was never created and never
                # billed, so retrying it is always safe.
                response = send_with_rate_limit_retry(
                    lambda: self._session.post(
                        f"{self._base_url}/deepresearch/tasks",
                        json=payload,
                    ),
                    self._max_rate_limit_retries,
                )
                data = response.json()

                if not response.ok:
                    rate_limit = (
                        rate_limit_detail_from_response(data, response.headers)
                        if response.status_code == 429
                        else None
                    )
                    return DeepResearchCreateResponse(
                        success=False,
                        error=_error_message(data, response.status_code),
                        rate_limit=rate_limit,
                    )

                return _parse_create_response(data)

            # Validation
            if not research_query or not research_query.strip():
                return DeepResearchCreateResponse(
                    success=False,
                    error="'query' is required and cannot be empty",
                )

            if len(research_query) > 25000:
                return DeepResearchCreateResponse(
                    success=False,
                    error=f"query exceeds 25,000 character limit ({len(research_query)} characters)",
                )

            files_error = _validate_file_contexts(files)
            if files_error:
                return DeepResearchCreateResponse(success=False, error=files_error)

            # Determine which mode to use (prefer mode over model)
            research_mode = (
                mode
                if mode is not None
                else (model if model is not None else "standard")
            )
            # Map "lite" to "standard" for backward compatibility
            if research_mode == "lite":
                research_mode = "standard"

            # Build payload - always send query (preferred), but also send input for backward compatibility
            # Infrastructure accepts both, but we prefer query
            payload = {
                "query": research_query,  # Always send query (preferred field)
                "mode": research_mode,  # Always send mode (preferred field)
                "output_formats": output_formats or ["markdown"],
            }

            # Also send input if it was provided (for backward compatibility with older API versions)
            if input:
                payload["input"] = input

            # Freeform-only fields — a workflow template supplies these instead
            if strategy:
                payload["strategy"] = strategy
            if research_strategy:
                payload["research_strategy"] = research_strategy
            if report_format:
                payload["report_format"] = report_format

            payload.update(
                self._build_shared_fields(
                    search=search,
                    urls=urls,
                    files=files,
                    deliverables=deliverables,
                    mcp_servers=mcp_servers,
                    previous_reports=previous_reports,
                    webhook_url=webhook_url,
                    alert_email=alert_email,
                    brand_collection_id=brand_collection_id,
                    cover_art=cover_art,
                    metadata=metadata,
                    hitl=hitl,
                    tools=tools,
                    code_execution=code_execution,
                    skills=skills,
                )
            )

            # A 429 here means the task was never created and never billed,
            # so retrying it is always safe.
            response = send_with_rate_limit_retry(
                lambda: self._session.post(
                    f"{self._base_url}/deepresearch/tasks",
                    json=payload,
                ),
                self._max_rate_limit_retries,
            )

            data = response.json()

            if not response.ok:
                rate_limit = (
                    rate_limit_detail_from_response(data, response.headers)
                    if response.status_code == 429
                    else None
                )
                return DeepResearchCreateResponse(
                    success=False,
                    error=_error_message(data, response.status_code),
                    rate_limit=rate_limit,
                )

            return _parse_create_response(data)

        except Exception as e:
            return DeepResearchCreateResponse(
                success=False,
                error=str(e),
            )

    def status(
        self, task_id: str, max_attempts: int = 5, *, version: Optional[int] = None
    ) -> DeepResearchStatusResponse:
        """
        Get the status of a deep research task.

        Pass ``version`` to read an earlier version of an edited report: its
        ``output``, ``sources``, ``pdf_url`` and ``deliverables``, with
        ``is_latest`` saying whether it is the current one. Only the task
        owner can read a version other than the current one.

        The status endpoint is idempotent and built to be polled, so transient
        failures are retried with exponential backoff + jitter instead of being
        reported as task failures. Treated as transient (and retried):
        connection errors and timeouts, HTTP 429/5xx (e.g. a 502 page from a
        proxy or gateway), and non-JSON or empty response bodies. Only a definitive error
        response (a 4xx other than 429 carrying a JSON error) is returned as a
        failure. A Retry-After header on a 429/503 lengthens the backoff.

        Polling is conditional: when the server sends an ETag, the next call
        for the same task sends it back as If-None-Match, and a 304 Not
        Modified returns the previous response without downloading it again.
        Servers that send no ETag are polled with plain requests.

        If the endpoint stays unreachable across every attempt, the result has
        ``success=False`` and ``unreachable=True`` — this means "couldn't read
        status", which is retryable and distinct from "the task failed". The
        completed report may still be retrievable.

        Args:
            task_id: Task ID to check
            max_attempts: Attempts before giving up as unreachable (default: 5)
            version: Report version to read (1 is the original). Omit it for
                the current version.

        Returns:
            DeepResearchStatusResponse with current status
        """
        status, _, _ = self._poll_status(task_id, max_attempts, version)
        return status

    def _poll_status(
        self, task_id: str, max_attempts: int = 5, version: Optional[int] = None
    ) -> Tuple[DeepResearchStatusResponse, bool, Optional[float]]:
        """
        Read a task's status, conditionally when an ETag is cached.

        Returns:
            (status, changed, retry_after): ``changed`` is False only when
            the server answered 304 Not Modified; ``retry_after`` is the
            server's polling hint in seconds, or None.
        """
        url = f"{self._base_url}/deepresearch/tasks/{task_id}/status"
        # Each version has its own ETag; caching it under the bare task ID
        # would answer a version read with the current report.
        cache_key = task_id if version is None else f"{task_id}@{version}"
        get_kwargs: Dict[str, Any] = {}
        if version is not None:
            get_kwargs["params"] = {"version": version}
        last_error = "status endpoint unreachable"

        for attempt in range(max_attempts):
            retry_after = None
            cached = self._poll_cache.get(cache_key)
            try:
                if cached is not None and cached[0]:
                    response = self._session.get(
                        url, headers={"If-None-Match": cached[0]}, **get_kwargs
                    )
                else:
                    response = self._session.get(url, **get_kwargs)
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))

                if response.status_code == 304:
                    if cached is not None:
                        # Not modified: the body is empty by definition, so
                        # reuse the last response rather than parse it.
                        self._poll_cache.move_to_end(cache_key)
                        return cached[1].model_copy(), False, retry_after
                    # A 304 we did not ask for has nothing to reuse.
                    last_error = "HTTP 304 without a cached response"
                elif response.status_code in _TRANSIENT_STATUS_CODES:
                    # Gateway/rate-limit/server blip — the task is unaffected.
                    last_error = f"HTTP {response.status_code}"
                else:
                    # An HTML 502 page or an empty body is a gateway artifact,
                    # not the task's real status. Guard before parsing so we
                    # never conflate a bad body with a failed task.
                    content_type = response.headers.get("content-type", "")
                    if (
                        "application/json" not in content_type.lower()
                        or not response.text.strip()
                    ):
                        last_error = (
                            f"non-JSON/empty status response (HTTP "
                            f"{response.status_code}, content-type: "
                            f"{content_type or 'none'})"
                        )
                    else:
                        data = response.json()
                        if not response.ok:
                            # Definitive error response (e.g. 4xx) — terminal.
                            return (
                                DeepResearchStatusResponse(
                                    success=False,
                                    error=data.get(
                                        "error", f"HTTP Error: {response.status_code}"
                                    ),
                                    error_code=data.get("code"),
                                ),
                                True,
                                retry_after,
                            )
                        data.pop("success", None)
                        try:
                            status = DeepResearchStatusResponse(success=True, **data)
                        except ValidationError as e:
                            # The server answered; retrying won't change the
                            # shape. Fail now instead of polling until timeout.
                            return (
                                DeepResearchStatusResponse(
                                    success=False,
                                    error=f"Unexpected status response: {e}",
                                ),
                                True,
                                retry_after,
                            )
                        etag = response.headers.get("ETag")
                        self._remember(
                            cache_key,
                            etag if isinstance(etag, str) else None,
                            status.model_copy(),
                        )
                        return status, True, retry_after

            except (requests.exceptions.RequestException, ValueError) as e:
                # Connection errors, timeouts, and JSON decode errors are all
                # transient drops of a single poll.
                last_error = str(e) or e.__class__.__name__

            if attempt < max_attempts - 1:
                # Exponential backoff capped at 30s, with jitter to avoid
                # synchronised retries hammering a recovering gateway. A
                # server-sent Retry-After is honoured when it asks for longer.
                delay = min(2 ** attempt, 30) + random.random()
                if retry_after is not None:
                    delay = max(delay, min(retry_after, _MAX_POLL_INTERVAL))
                time.sleep(delay)

        return (
            DeepResearchStatusResponse(
                success=False,
                unreachable=True,
                error=(
                    f"Status endpoint unreachable after {max_attempts} attempts: "
                    f"{last_error}"
                ),
            ),
            True,
            None,
        )

    def _remember(
        self, task_id: str, etag: Optional[str], status: DeepResearchStatusResponse
    ) -> None:
        """Keep a task's latest status and ETag, evicting the stalest task."""
        self._poll_cache[task_id] = (etag, status)
        self._poll_cache.move_to_end(task_id)
        while len(self._poll_cache) > _POLL_CACHE_SIZE:
            self._poll_cache.popitem(last=False)

    def wait(
        self,
        task_id: str,
        poll_interval: Optional[float] = None,
        max_wait_time: int = 7200,
        on_progress: Optional[Callable[[DeepResearchStatusResponse], None]] = None,
        on_interaction: Optional[Callable[[Interaction], Optional[Dict[str, Any]]]] = None,
    ) -> DeepResearchStatusResponse:
        """
        Wait for a task to complete with automatic polling.

        Args:
            task_id: Task ID to wait for
            poll_interval: Seconds between polls. When not set, the server's
                Retry-After hint is used (clamped to 1-30 seconds), else 5.
            max_wait_time: Maximum wait time in seconds (default: 7200)
            on_progress: Callback for progress updates. Not called again for
                a poll the server answers 304 Not Modified.
            on_interaction: Callback for HITL checkpoints. Receives the Interaction
                object and should return a response dict to submit, or None to skip.
                When a response is returned, it is automatically submitted via respond()
                and polling continues at the normal interval. The callback runs once
                per interaction; it is only called again for the same interaction if
                it returned None or the response could not be submitted.

        Returns:
            Final task status

        Raises:
            TimeoutError: If max_wait_time is exceeded (including while the
                status endpoint stays unreachable)
            ValueError: If task fails or is cancelled, or status returns a
                definitive (non-transient) error
        """
        start_time = time.time()
        answered = set()

        while True:
            status, changed, retry_after = self._poll_status(task_id)

            if not status.success:
                # A transiently unreachable status endpoint is not a task
                # failure — keep polling within max_wait_time, since the task
                # may well be running (or already completed) server-side.
                if status.unreachable:
                    elapsed = time.time() - start_time
                    if elapsed > max_wait_time:
                        raise TimeoutError(
                            f"Status endpoint unreachable for {max_wait_time} "
                            f"seconds: {status.error}"
                        )
                    time.sleep(_next_poll_interval(poll_interval, None))
                    continue
                raise ValueError(f"Failed to get status: {status.error}")

            # Notify progress callback
            if on_progress and changed:
                on_progress(status)

            # HITL checkpoint handling. The task can still report the same
            # checkpoint for a poll or two after a response is accepted, so
            # each interaction is answered at most once.
            interaction = status.interaction
            if (
                on_interaction
                and interaction
                and interaction.interaction_id not in answered
                and status.status
                in (DeepResearchStatus.AWAITING_INPUT, DeepResearchStatus.PAUSED)
            ):
                response = on_interaction(interaction)
                if response:
                    result = self.respond(task_id, interaction.interaction_id, response)
                    if result.success:
                        answered.add(interaction.interaction_id)

            # Terminal states
            if status.status == DeepResearchStatus.COMPLETED:
                return status
            elif status.status == DeepResearchStatus.FAILED:
                raise ValueError(f"Task failed: {status.error_message or status.error}")
            elif status.status == DeepResearchStatus.CANCELLED:
                raise ValueError("Task was cancelled")

            # Check timeout
            elapsed = time.time() - start_time
            if elapsed > max_wait_time:
                raise TimeoutError(
                    f"Task did not complete within {max_wait_time} seconds"
                )

            # Wait before next poll
            time.sleep(_next_poll_interval(poll_interval, retry_after))

    def stream(
        self,
        task_id: str,
        on_message: Optional[Callable[[Any], None]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
        on_complete: Optional[Callable[[DeepResearchStatusResponse], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
    ) -> None:
        """
        Stream real-time updates for a task.

        Progress callbacks are not repeated for a poll the server answers 304
        Not Modified. The poll interval follows the server's Retry-After hint (clamped to 1-30
        seconds), else 5 seconds.

        Args:
            task_id: Task ID to stream
            on_message: Callback for new messages
            on_progress: Callback for progress updates (current, total)
            on_complete: Callback when task completes
            on_error: Callback for errors
        """
        last_message_count = 0

        while True:
            try:
                status, changed, retry_after = self._poll_status(task_id)

                if not status.success:
                    if on_error:
                        on_error(ValueError(status.error))
                    return

                # Progress updates
                if changed and status.progress and on_progress:
                    on_progress(
                        status.progress.current_step,
                        status.progress.total_steps,
                    )

                # New messages
                if status.messages and on_message:
                    new_messages = status.messages[last_message_count:]
                    for msg in new_messages:
                        on_message(msg)
                    last_message_count = len(status.messages)

                # Terminal states
                if status.status == DeepResearchStatus.COMPLETED:
                    if on_complete:
                        on_complete(status)
                    return
                elif status.status in [
                    DeepResearchStatus.FAILED,
                    DeepResearchStatus.CANCELLED,
                ]:
                    if on_error:
                        on_error(
                            ValueError(
                                f"Task {getattr(status.status, 'value', status.status)}: {status.error}"
                            )
                        )
                    return

                # Wait before next poll
                time.sleep(_next_poll_interval(None, retry_after))

            except Exception as e:
                if on_error:
                    on_error(e)
                raise

    def list(
        self,
        limit: Optional[int] = None,
        exclude_workflow_tasks: bool = False,
    ) -> DeepResearchListResponse:
        """
        List all deep research tasks for the authenticated API key.

        Args:
            limit: Maximum number of tasks to return (1-100, default: all if not specified)
            exclude_workflow_tasks: Leave out the tasks that a workflow run made (a newer server;
                an older server ignores it). A task that a one-step workflow made has `workflow_one_step`. Default: False.

        Returns:
            DeepResearchListResponse with list of tasks
        """
        try:
            # Build query parameters
            params = {}
            if limit is not None:
                params["limit"] = limit
            if exclude_workflow_tasks:
                params["exclude_workflow_tasks"] = "true"

            response = self._session.get(
                f"{self._base_url}/deepresearch/list",
                params=params,
            )

            data = response.json()

            if not response.ok:
                return DeepResearchListResponse(
                    success=False,
                    error=data.get("error", f"HTTP Error: {response.status_code}"),
                )

            return DeepResearchListResponse(success=True, data=data)

        except Exception as e:
            return DeepResearchListResponse(
                success=False,
                error=str(e),
            )

    def update(self, task_id: str, instruction: str) -> DeepResearchUpdateResponse:
        """
        Add a follow-up instruction to a running task.

        Args:
            task_id: Task ID to update
            instruction: Follow-up instruction

        Returns:
            DeepResearchUpdateResponse
        """
        try:
            if not instruction or not instruction.strip():
                return DeepResearchUpdateResponse(
                    success=False,
                    error="instruction is required and cannot be empty",
                )

            response = self._session.post(
                f"{self._base_url}/deepresearch/tasks/{task_id}/update",
                json={"instruction": instruction},
            )

            data = response.json()

            if not response.ok:
                return DeepResearchUpdateResponse(
                    success=False,
                    error=data.get("error", f"HTTP Error: {response.status_code}"),
                )

            data.pop("success", None)
            return DeepResearchUpdateResponse(success=True, **data)

        except Exception as e:
            return DeepResearchUpdateResponse(
                success=False,
                error=str(e),
            )

    def respond(
        self, task_id: str, interaction_id: str, response: Dict[str, Any]
    ) -> DeepResearchRespondResponse:
        """
        Respond to a HITL checkpoint.

        When a task is in 'awaiting_input' or 'paused' status, call this method
        with the interaction_id from the task's interaction field and the appropriate
        response data for the checkpoint type.

        Args:
            task_id: Task ID to respond to
            interaction_id: The interaction_id from the task's interaction field
            response: Response data matching the checkpoint type:
                - planning_questions: {"answers": [{"question": str, "answer": str}]}
                - plan_review: {"approved": bool, "modifications": str (optional)}
                - source_review: {"included_domains": [str], "excluded_domains": [str]}
                - outline_review: {"approved": bool, "modifications": str (optional)}

        Returns:
            DeepResearchRespondResponse with updated status
        """
        try:
            payload = {
                "interaction_id": interaction_id,
                "response": response,
            }

            resp = self._session.post(
                f"{self._base_url}/deepresearch/tasks/{task_id}/respond",
                json=payload,
            )

            data = resp.json()

            if not resp.ok:
                return DeepResearchRespondResponse(
                    success=False,
                    error=data.get("error", f"HTTP Error: {resp.status_code}"),
                )

            data.pop("success", None)
            return DeepResearchRespondResponse(success=True, **data)

        except Exception as e:
            return DeepResearchRespondResponse(
                success=False,
                error=str(e),
            )

    def respond_planning_questions(
        self,
        task_id: str,
        interaction_id: str,
        answers: List[tuple],
    ) -> DeepResearchRespondResponse:
        """
        Convenience method to respond to a planning_questions checkpoint.

        Args:
            task_id: Task ID
            interaction_id: The interaction_id from the checkpoint
            answers: List of (question, answer) tuples

        Returns:
            DeepResearchRespondResponse
        """
        return self.respond(task_id, interaction_id, {
            "answers": [{"question": q, "answer": a} for q, a in answers]
        })

    def approve_plan(
        self,
        task_id: str,
        interaction_id: str,
        modifications: Optional[str] = None,
    ) -> DeepResearchRespondResponse:
        """
        Convenience method to approve (or request modifications to) a plan_review checkpoint.

        Args:
            task_id: Task ID
            interaction_id: The interaction_id from the checkpoint
            modifications: Optional modification instructions (sets approved=False)

        Returns:
            DeepResearchRespondResponse
        """
        resp: Dict[str, Any] = {"approved": True}
        if modifications:
            resp["approved"] = False
            resp["modifications"] = modifications
        return self.respond(task_id, interaction_id, resp)

    def respond_source_review(
        self,
        task_id: str,
        interaction_id: str,
        included_domains: Optional[List[str]] = None,
        excluded_domains: Optional[List[str]] = None,
    ) -> DeepResearchRespondResponse:
        """
        Convenience method to respond to a source_review checkpoint.

        Args:
            task_id: Task ID
            interaction_id: The interaction_id from the checkpoint
            included_domains: Domains to include (empty list = accept AI recommendations)
            excluded_domains: Domains to exclude (empty list = accept AI recommendations)

        Returns:
            DeepResearchRespondResponse
        """
        return self.respond(task_id, interaction_id, {
            "included_domains": included_domains or [],
            "excluded_domains": excluded_domains or [],
        })

    def approve_outline(
        self,
        task_id: str,
        interaction_id: str,
        modifications: Optional[str] = None,
    ) -> DeepResearchRespondResponse:
        """
        Convenience method to approve (or request modifications to) an outline_review checkpoint.

        Args:
            task_id: Task ID
            interaction_id: The interaction_id from the checkpoint
            modifications: Optional modification instructions (sets approved=False)

        Returns:
            DeepResearchRespondResponse
        """
        resp: Dict[str, Any] = {"approved": True}
        if modifications:
            resp["approved"] = False
            resp["modifications"] = modifications
        return self.respond(task_id, interaction_id, resp)

    def cancel(self, task_id: str) -> DeepResearchCancelResponse:
        """
        Cancel a running task.

        Args:
            task_id: Task ID to cancel

        Returns:
            DeepResearchCancelResponse
        """
        try:
            response = self._session.post(
                f"{self._base_url}/deepresearch/tasks/{task_id}/cancel",
                json={},
            )

            data = response.json()

            if not response.ok:
                return DeepResearchCancelResponse(
                    success=False,
                    error=data.get("error", f"HTTP Error: {response.status_code}"),
                )

            data.pop("success", None)
            return DeepResearchCancelResponse(success=True, **data)

        except Exception as e:
            return DeepResearchCancelResponse(
                success=False,
                error=str(e),
            )

    def delete(self, task_id: str) -> DeepResearchDeleteResponse:
        """
        Delete a task.

        Args:
            task_id: Task ID to delete

        Returns:
            DeepResearchDeleteResponse
        """
        try:
            response = self._session.delete(
                f"{self._base_url}/deepresearch/tasks/{task_id}/delete",
            )

            data = response.json()

            if not response.ok:
                return DeepResearchDeleteResponse(
                    success=False,
                    error=data.get("error", f"HTTP Error: {response.status_code}"),
                )

            data.pop("success", None)
            return DeepResearchDeleteResponse(success=True, **data)

        except Exception as e:
            return DeepResearchDeleteResponse(
                success=False,
                error=str(e),
            )

    def get_assets(
        self, task_id: str, asset_id: str, token: Optional[str] = None
    ) -> bytes:
        """
        Get authenticated assets (images, charts, deliverables, PDFs) for a task.

        Args:
            task_id: The deepresearch_id of the task
            asset_id: The asset ID (image_id, deliverable id, or pdf_id)
            token: Optional asset access token (alternative to API key)

        Returns:
            Binary asset data (bytes)

        Raises:
            RateLimitError: If the request is rate limited (HTTP 429)
            requests.HTTPError: If the request fails for any other reason
            ValueError: If neither token nor API key is available
        """
        try:
            url = f"{self._base_url}/deepresearch/tasks/{task_id}/assets/{asset_id}"

            if token:
                # Token is passed as query parameter; strip auth headers for this request
                sdk_headers = {
                    k: v
                    for k, v in self._headers.items()
                    if k.startswith("X-Valyu-") or k == "User-Agent"
                }
                url += f"?token={token}"
                response = self._session.get(url, headers=sdk_headers)
            else:
                response = self._session.get(url)

            if not response.ok:
                error_data = (
                    response.json()
                    if response.headers.get("content-type", "").startswith(
                        "application/json"
                    )
                    else {}
                )
                if response.status_code == 429:
                    detail = rate_limit_detail_from_response(
                        error_data, response.headers
                    )
                    message = (
                        error_data.get("message")
                        or error_data.get("error")
                        or "Too many requests"
                    )
                    raise RateLimitError(message, detail)
                raise requests.HTTPError(
                    f"HTTP {response.status_code}: {error_data.get('error', response.text)}"
                )

            return response.content

        except RateLimitError:
            raise
        except requests.HTTPError:
            raise
        except Exception as e:
            raise ValueError(f"Failed to get asset: {str(e)}")

    def toggle_public(
        self, task_id: str, is_public: bool
    ) -> DeepResearchTogglePublicResponse:
        """
        Toggle the public flag for a task.

        Args:
            task_id: Task ID
            is_public: Whether the task should be public

        Returns:
            DeepResearchTogglePublicResponse
        """
        try:
            response = self._session.post(
                f"{self._base_url}/deepresearch/tasks/{task_id}/public",
                json={"public": is_public},
            )

            data = response.json()

            if not response.ok:
                return DeepResearchTogglePublicResponse(
                    success=False,
                    error=data.get("error", f"HTTP Error: {response.status_code}"),
                )

            data.pop("success", None)
            return DeepResearchTogglePublicResponse(success=True, **data)

        except Exception as e:
            return DeepResearchTogglePublicResponse(
                success=False,
                error=str(e),
            )

    # ------------------------------------------------------------------
    # Report editing
    # ------------------------------------------------------------------

    @staticmethod
    def _edit_response(response) -> DeepResearchEditResponse:
        """
        Parse an edit response. A failed request keeps its ``code`` (and the
        ``candidates`` of an ambiguous focus); a record the SDK can't parse is
        a definitive failure.
        """
        data = response.json()
        if not response.ok:
            body = data if isinstance(data, dict) else {}
            candidates = body.get("candidates")
            return DeepResearchEditResponse(
                success=False,
                error=_error_message(body, response.status_code),
                error_code=body.get("code"),
                candidates=candidates if isinstance(candidates, list) else None,
                status_code=response.status_code,
                rate_limit=(
                    rate_limit_detail_from_response(body, response.headers)
                    if response.status_code == 429
                    else None
                ),
            )
        data.pop("success", None)
        try:
            return DeepResearchEditResponse(success=True, **data)
        except ValidationError as e:
            return DeepResearchEditResponse(
                success=False,
                error=f"Unexpected edit response: {e}",
                status_code=response.status_code,
            )

    @staticmethod
    def _simple_response(response, model):
        """Parse a list or restore response into ``model``."""
        data = response.json()
        if not response.ok:
            return model(
                success=False,
                error=_error_message(data, response.status_code),
                error_code=data.get("code") if isinstance(data, dict) else None,
            )
        data.pop("success", None)
        return model(success=True, **data)

    def edit(
        self,
        task_id: str,
        instruction: str,
        target: Optional[Union[DeepResearchEditTarget, Dict[str, Any]]] = None,
        focus: Optional[Union[DeepResearchEditFocus, Dict[str, Any]]] = None,
        base_version: Optional[int] = None,
        citations: Optional[Literal["stable", "compact"]] = None,
        wait_seconds: Optional[float] = None,
        idempotency_key: Optional[str] = None,
    ) -> DeepResearchEditResponse:
        """
        Make small, targeted edits to a finished DeepResearch report or
        deliverable with a plain-language instruction. Untouched text stays
        exactly as it was, citations stay consistent, and every edit creates
        a new version you can restore.

        The task must be completed and ``editable`` in its status. The edit
        runs in the background: the response has ``status="running"`` and an
        ``edit_id`` to pass to ``wait_for_edit()`` or ``get_edit()``. With
        ``wait_seconds``, an edit that finishes in time comes back complete.
        A declined edit (``status="declined"``) is a normal outcome: read
        ``decline.code`` and ``decline.suggestion``.

        Args:
            task_id: The deepresearch_id of a completed task
            instruction: What to change, in plain language (1 to 4000 characters)
            target: ``{"kind": "report"}`` (default) or
                ``{"kind": "deliverable", "deliverable_id": "f_01"}``
            focus: A passage or section to edit (``DeepResearchEditFocus`` or dict)
            base_version: The version you read. If the report has moved on
                since, the request fails with ``edit.revision_conflict``.
            citations: ``"stable"`` (default) keeps citation numbers;
                ``"compact"`` renumbers them by first appearance
            wait_seconds: Wait up to this many seconds (0 to 20) for the edit
                to finish before returning
            idempotency_key: Sending the same key again returns the same edit
                instead of starting another one

        Returns:
            DeepResearchEditResponse. ``success=False`` means the request was
            rejected; ``error_code`` says why (for example ``edit.in_progress``
            or ``focus.ambiguous``, with ``candidates``).
        """
        try:
            if not instruction or not instruction.strip():
                return DeepResearchEditResponse(
                    success=False,
                    error="instruction is required and cannot be empty",
                )

            payload: Dict[str, Any] = {"instruction": instruction}
            # The endpoint rejects unknown and null fields, so only set keys go out.
            if target is not None:
                payload["target"] = (
                    target.model_dump(exclude_none=True)
                    if isinstance(target, DeepResearchEditTarget)
                    else {k: v for k, v in target.items() if v is not None}
                )
            if focus is not None:
                payload["focus"] = (
                    focus.model_dump(exclude_none=True)
                    if isinstance(focus, DeepResearchEditFocus)
                    else {k: v for k, v in focus.items() if v is not None}
                )
            if base_version is not None:
                payload["base_version"] = base_version
            if citations is not None:
                payload["citations"] = citations
            if wait_seconds is not None:
                payload["wait_seconds"] = wait_seconds

            post_kwargs: Dict[str, Any] = {"json": payload}
            if idempotency_key:
                post_kwargs["headers"] = {"Idempotency-Key": idempotency_key}

            # A 429 means the edit was not started, so retrying is safe.
            response = send_with_rate_limit_retry(
                lambda: self._session.post(
                    f"{self._base_url}/deepresearch/tasks/{task_id}/edit",
                    **post_kwargs,
                ),
                self._max_rate_limit_retries,
            )
            return self._edit_response(response)

        except Exception as e:
            return DeepResearchEditResponse(success=False, error=str(e))

    def get_edit(self, task_id: str, edit_id: str) -> DeepResearchEditResponse:
        """
        Get one edit of a task.

        Args:
            task_id: The deepresearch_id of the task
            edit_id: The edit_id returned by ``edit()``

        Returns:
            DeepResearchEditResponse with the edit's current status
        """
        try:
            response = self._session.get(
                f"{self._base_url}/deepresearch/tasks/{task_id}/edits/{edit_id}"
            )
            return self._edit_response(response)

        except Exception as e:
            return DeepResearchEditResponse(success=False, error=str(e))

    def list_edits(self, task_id: str) -> DeepResearchEditListResponse:
        """
        List the edits of a task.

        Args:
            task_id: The deepresearch_id of the task

        Returns:
            DeepResearchEditListResponse with ``edits``
        """
        try:
            response = self._session.get(
                f"{self._base_url}/deepresearch/tasks/{task_id}/edits"
            )
            return self._simple_response(response, DeepResearchEditListResponse)

        except Exception as e:
            return DeepResearchEditListResponse(success=False, error=str(e))

    def wait_for_edit(
        self,
        task_id: str,
        edit_id: str,
        poll_interval: Optional[float] = None,
        max_wait_time: float = 600,
    ) -> DeepResearchEditResponse:
        """
        Wait for an edit to finish, polling ``get_edit()``.

        Returns the finished edit whether it was applied, declined or failed;
        check ``status``. A temporary error while polling (HTTP 429/5xx or a
        network error) is retried until ``max_wait_time``.

        Args:
            task_id: The deepresearch_id of the task
            edit_id: The edit_id returned by ``edit()``
            poll_interval: Seconds between polls. When not set, the edit's
                ``retry_after_seconds`` hint is used (clamped to 1-30
                seconds), else 5.
            max_wait_time: Maximum wait time in seconds (default: 600)

        Returns:
            The finished DeepResearchEditResponse

        Raises:
            TimeoutError: If the edit is still running after max_wait_time
            ValueError: If the edit cannot be read (for example HTTP 404)
        """
        start_time = time.time()
        while True:
            edit = self.get_edit(task_id, edit_id)
            retry_after = None
            if edit.success:
                if edit.is_terminal:
                    return edit
                retry_after = edit.retry_after_seconds
            elif (
                edit.status_code is not None
                and edit.status_code not in _TRANSIENT_STATUS_CODES
            ):
                raise ValueError(f"Failed to get edit: {edit.error}")
            elif edit.rate_limit is not None:
                retry_after = edit.rate_limit.retry_after

            if time.time() - start_time > max_wait_time:
                raise TimeoutError(
                    f"Edit did not finish within {max_wait_time} seconds"
                )
            time.sleep(_next_poll_interval(poll_interval, retry_after))

    def list_versions(self, task_id: str) -> DeepResearchVersionListResponse:
        """
        List the versions of a report. Version 1 is the original; every
        applied edit or restore adds one.

        Args:
            task_id: The deepresearch_id of the task

        Returns:
            DeepResearchVersionListResponse with ``head`` and ``versions``
        """
        try:
            response = self._session.get(
                f"{self._base_url}/deepresearch/tasks/{task_id}/versions"
            )
            return self._simple_response(response, DeepResearchVersionListResponse)

        except Exception as e:
            return DeepResearchVersionListResponse(success=False, error=str(e))

    def restore_version(
        self, task_id: str, version: int
    ) -> DeepResearchVersionRestoreResponse:
        """
        Restore an earlier version of a report. This adds a new current
        version equal to ``version``; no version is deleted.

        Args:
            task_id: The deepresearch_id of the task
            version: The version to restore

        Returns:
            DeepResearchVersionRestoreResponse with the new ``version`` and
            ``restored_from``
        """
        try:
            response = send_with_rate_limit_retry(
                lambda: self._session.post(
                    f"{self._base_url}/deepresearch/tasks/{task_id}/versions/{version}/restore",
                    json={},
                ),
                self._max_rate_limit_retries,
            )
            return self._simple_response(response, DeepResearchVersionRestoreResponse)

        except Exception as e:
            return DeepResearchVersionRestoreResponse(success=False, error=str(e))
