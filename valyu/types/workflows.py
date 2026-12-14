"""
Workflow types for Valyu SDK

Workflows are templated DeepResearch starting points. A workflow defines a
prompt/strategy/report format with typed {variable} placeholders; running it
with workflow_params expands the template into a normal DeepResearch task.
"""

from pydantic import BaseModel
from typing import Any, Dict, List, Literal, Optional, TypedDict, Union


WorkflowMode = Literal["instant", "fast", "standard", "heavy", "max"]

# Mode as read from a response: a value newer than this SDK stays a plain string.
_ResponseMode = Union[WorkflowMode, str]

WorkflowVariableType = Literal["text", "textarea", "number", "date", "enum"]


class WorkflowVariableValidation(BaseModel):
    """Validation rules for a workflow variable."""

    min_length: Optional[int] = None
    max_length: Optional[int] = None
    pattern: Optional[str] = None
    enum: Optional[List[str]] = None


class WorkflowVariable(BaseModel):
    """A typed {variable} placeholder in a workflow template."""

    key: str
    label: Optional[str] = None
    type: Optional[WorkflowVariableType] = None
    required: Optional[bool] = None
    placeholder: Optional[str] = None
    help: Optional[str] = None
    examples: Optional[List[str]] = None
    validation: Optional[WorkflowVariableValidation] = None


class WorkflowDeliverable(BaseModel):
    """A file deliverable the workflow generates (CSV, Excel, PowerPoint, ...)."""

    type: str
    description: Optional[str] = None


class WorkflowTools(BaseModel):
    """Optional tools the workflow enables for the research agent."""

    code_execution: Optional[bool] = None
    screenshots: Optional[bool] = None
    browser_use: Optional[bool] = None
    charts: Optional[bool] = None


class Workflow(BaseModel):
    """A workflow as returned by list/get endpoints."""

    slug: str
    version: Optional[int] = None
    vertical: Optional[str] = None
    tags: Optional[List[str]] = None
    title: Optional[str] = None
    subtitle: Optional[str] = None
    description: Optional[str] = None
    popular: Optional[bool] = None
    recommended_mode: Optional[_ResponseMode] = None
    estimated_time: Optional[str] = None
    is_valyu: Optional[bool] = None
    owner_org_id: Optional[str] = None
    variables: Optional[List[WorkflowVariable]] = None
    deliverables: Optional[List[WorkflowDeliverable]] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    # Template fields — present on detail responses and list with expand=True
    prompt: Optional[str] = None
    strategy: Optional[str] = None
    report_format: Optional[str] = None
    tools: Optional[WorkflowTools] = None
    changelog: Optional[str] = None


class WorkflowVersionSummary(BaseModel):
    """A single entry in a workflow's version history."""

    version: int
    recommended_mode: Optional[_ResponseMode] = None
    estimated_time: Optional[str] = None
    changelog: Optional[str] = None
    created_at: Optional[str] = None
    is_current: Optional[bool] = None


class WorkflowRunInfo(BaseModel):
    """Workflow attribution on a DeepResearch task created from a workflow."""

    slug: Optional[str] = None
    version: Optional[int] = None


class ResolvedWorkflowTemplate(BaseModel):
    """The expanded template returned by preview."""

    input: Optional[str] = None
    research_strategy: Optional[str] = None
    report_format: Optional[str] = None
    deliverables: Optional[List[WorkflowDeliverable]] = None
    mode: Optional[_ResponseMode] = None
    tools: Optional[WorkflowTools] = None


class WorkflowsListResponse(BaseModel):
    """Response from listing workflows."""

    success: bool
    workflows: Optional[List[Workflow]] = None
    total: Optional[int] = None
    next_cursor: Optional[str] = None
    verticals: Optional[List[str]] = None
    error: Optional[str] = None


class WorkflowResponse(BaseModel):
    """Response from getting, creating, or updating a workflow."""

    success: bool
    workflow: Optional[Workflow] = None
    error: Optional[str] = None


class WorkflowVersionsResponse(BaseModel):
    """Response from listing a workflow's version history."""

    success: bool
    slug: Optional[str] = None
    versions: Optional[List[WorkflowVersionSummary]] = None
    error: Optional[str] = None


class WorkflowPreviewResponse(BaseModel):
    """Response from previewing a workflow with params (no task created)."""

    success: bool
    workflow: Optional[WorkflowRunInfo] = None
    resolved: Optional[ResolvedWorkflowTemplate] = None
    estimated_credits: Optional[float] = None
    error: Optional[str] = None


class WorkflowDeleteResponse(BaseModel):
    """Response from deleting a workflow."""

    success: bool
    slug: Optional[str] = None
    deleted_at: Optional[str] = None
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Graph workflows (definitions and runs): /workflows
#
# A definition is plain data: typed inputs, optional modules and a graph of
# steps. The TypedDicts below describe what the API accepts. Every method also
# takes a plain dict, and the API checks the definition (see
# `workflows.definitions.validate`).
# ---------------------------------------------------------------------------

WorkflowTier = Literal["fast", "standard", "heavy"]
WorkflowStepMode = Literal["fast", "standard", "heavy", "max"]
WorkflowRunStatus = Literal["queued", "running", "awaiting_input", "completed", "failed", "cancelled"]
WorkflowStepStatus = Literal[
    "pending", "ready", "dispatching", "running", "qa", "done", "failed", "blocked", "awaiting_input", "skipped"
]
WorkflowStepKind = Literal["research", "verify", "output", "qa_gate", "checkpoint", "publish"]
WorkflowOutputType = Literal["xlsx", "csv", "docx", "pptx", "html", "json", "md", "pdf"]


class WorkflowIssue(TypedDict, total=False):
    """One compile issue, as in `errors` and `warnings` of `definitions.validate()` and in
    `details["errors"]` of a refused save (422 `workflow_definition.invalid`).
    `step` and `path` are set where they apply, for example `["steps", "R1", "query"]`."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    step: str
    path: List[Union[str, int]]
    field: str


# A research step input. "from" is `<step>.report`, `<step>.output_data`,
# `<step>.file` or `<step>.research_data` (through a gate: `<gate>.<origin>.report`).
# "from" and "as" are Python keywords, so this uses the functional form.
WorkflowStepBinding = TypedDict(
    "WorkflowStepBinding",
    {
        "from": str,
        "as": Literal["previous_report", "attachment", "data", "research_data"],
        "carry": Literal["cited", "all", "none"],
        "max_sources": int,
        "tables": Union[Literal["all"], List[str]],
        "optional": bool,
    },
    total=False,
)


WorkflowForEach = TypedDict(
    "WorkflowForEach",
    {
        "from": str,  # `<step>.output_data`, or `inputs.<name>` for a `list` input
        "path": str,  # where the list is in the data of a step; leave it out for `inputs.<name>`
        "key": str,
        "on_item_failure": Literal["continue", "fail_step"],
    },
    total=False,
)


class WorkflowPreviousRun(TypedDict, total=False):
    """An entry of `previous_run` on a research step: an output of the latest completed run of the
    same definition (same organisation), resolved when the run starts. `step` names a research step.
    `output` is "report" (the default) or "output_data" (the step needs an `output_schema`).
    With no earlier run the step runs and its brief says so, unless `required` is true (then the run does not start)."""

    step: str
    output: Literal["report", "output_data"]
    carry: Literal["cited", "all", "none"]
    max_sources: int
    required: bool


class WorkflowListItem(TypedDict, total=False):
    """The type of one item of a `list` input: `string` (with `max_length`), `enum` (with `values`)
    or `object` (with `fields`: 1 to 10 fields, each `{"type": "string", "max_length": n}` or `{"type": "number"}`)."""

    type: Literal["string", "enum", "object"]
    max_length: int
    values: List[str]
    fields: Dict[str, Dict[str, Any]]


class WorkflowInputDef(TypedDict, total=False):
    """An input of a definition. `type` is string (needs `max_length`), number (`min`, `max`), date,
    enum (`values`, `default`), list or file (`accept`). A `list` input needs `item` and `max_items`
    (at most 100); a for-each step reads it with `for_each.from` set to `inputs.<name>`.
    `ui` holds hints for an editor."""

    type: Literal["string", "number", "date", "enum", "list", "file"]
    required: bool
    description: str
    max_length: int
    min: float
    max: float
    values: List[str]
    default: str
    item: WorkflowListItem  # list
    max_items: int  # list
    accept: List[str]  # file: media types
    ui: Dict[str, Any]


class WorkflowCustomAgent(TypedDict, total=False):
    """Exactly one of name ("owner/slug"), id or slug. `version` is optional."""

    name: str
    id: str
    slug: str
    version: Union[int, str]


class WorkflowStepSettings(TypedDict, total=False):
    """Per-step task settings. A field a step does not set keeps the task default."""

    search_params: Dict[str, Any]
    tools: Dict[str, Any]
    hitl: Dict[str, Any]
    report_length: int
    urls: List[str]
    previous_reports: List[str]
    mcp_servers: List[Dict[str, Any]]
    custom_agent: WorkflowCustomAgent


class WorkflowStep(TypedDict, total=False):
    """One step. `kind` is research, verify, output, qa_gate, checkpoint or publish.
    Other fields depend on the kind. The server refuses a field that the kind does not
    have, and names it in the issue `path`."""

    kind: WorkflowStepKind
    when: str
    after: List[str]
    description: str
    query: str
    research_strategy: str
    report_format: str
    mode: WorkflowStepMode
    owns: List[str]
    mentions: List[str]
    outline_pins: List[str]
    output_formats: List[Any]  # a workflow of ONE step only
    deliverables: List[Dict[str, Any]]  # a workflow of ONE step only
    deliverables_template: bool
    inputs: List[Any]
    settings: WorkflowStepSettings
    output_schema: Dict[str, Any]
    list_check: Union[bool, Dict[str, str]]
    for_each: WorkflowForEach
    previous_run: List[WorkflowPreviousRun]  # research step: outputs of the latest completed run of this definition
    attach_inputs: List[str]
    type: WorkflowOutputType  # output step: the file type
    program: str  # output step: "agent" or "fixed:<name>@<version>"
    instructions: str  # output step, program "agent" only. Required, except for type "pdf" (optional: a summary request gives a short PDF)
    tables: Dict[str, Union[Literal["all"], List[str]]]  # output step, program "agent": per `<step>.research_data` ref
    brand_collection_id: str
    checks: List[str]  # qa_gate step
    reviews: List[str]  # checkpoint step
    visibility: str
    tier: WorkflowTier
    readthrough: bool


class WorkflowLoopUntil(TypedDict, total=False):
    """Stop condition of a loop. Either a data test (`ref` and `path`, with exactly one of
    `count_gte`, `count_lte`, `exists`, `equals`) or `verify`. `outputs` works with both."""

    ref: str  # data test: "<step>.output_data" of a body step that has an output_schema
    path: str  # data test: property names joined with "."
    count_gte: int
    count_lte: int
    exists: bool
    equals: Union[str, int, float, bool]
    verify: Dict[str, Any]  # {"ref": "<step>.report", "tier"?, "readthrough"?}
    outputs: List[Dict[str, str]]  # [{"ref": "<step>.<output>", "visibility"?}] of the last round that ran


class WorkflowLoopCarry(TypedDict):
    """Gives a body step, in rounds 2 and later, what the round before made. Round 1 gets nothing.

    `previous` is one ref, or a list of 1 to 3 refs with no repeat. Each ref is
    "<step>.output_data" (data, as a JSON file), "<step>.report" (a research body step, bound as a
    previous report) or "<verify step>.findings" (what a verify body step found, as a JSON file).
    The verify step can be your own or the one that `until.verify` adds, "<loop>_until.findings".
    """

    previous: Union[str, List[str]]


class WorkflowLoop(TypedDict, total=False):
    """A group of 1 to 5 steps that repeats up to `max_rounds` times (2 to 5). It stops early
    when `until` holds. `carry` is keyed by body step id."""

    steps: List[str]
    max_rounds: int
    until: WorkflowLoopUntil
    carry: Dict[str, WorkflowLoopCarry]
    on_max_rounds: Literal["warn", "fail"]
    description: str


class WorkflowRunLoopView(TypedDict, total=False):
    """An entry of `loops` in a run read. `stop` is `condition_met`, `max_rounds`, or None while
    the loop runs. `value` is what the condition measured on the last round that ran."""

    id: str
    steps: List[str]
    max_rounds: int
    rounds_run: int
    stop: Optional[Literal["condition_met", "max_rounds"]]
    value: Optional[Union[int, float, str, bool]]
    until: Dict[str, Any]  # {"step", "path", "count_gte"...} or {"step", "verify": True}


class WorkflowStepLoopMark(TypedDict):
    """`loop` on a run step that is a copy of a loop body step."""

    id: str
    step: str
    round: int
    of: int


class WorkflowTriggerBlock(TypedDict, total=False):
    """A monitor trigger block of a definition (`triggers[<id>]`). It says what a monitor watches
    for. The API builds the extract schema from the workflow inputs."""

    kind: Literal["monitor"]
    label: str
    query: str  # 1 to 2,000 characters of fixed text
    sources: List[str]  # for example "arxiv", "pubmed", "biorxiv", "ap", "clinicaltrials"


WorkflowActivationStatus = Literal[
    "off",  # old records only: the API now reads a turned-off activation as "paused"
    "paused",  # you paused it with `activations.pause()`
    "active",
    "paused_failures",
    "paused_credits",
    "paused_definition",
    "paused_conflict",
]

WorkflowActivationEventStatus = Literal[
    "started",
    "failed_missing_input",
    "capped",
    "held",
    "dropped",
    "duplicate",
    "failed_to_start",
    "skipped_credits",
    "skipped_off",
]


class WorkflowActivation(TypedDict, total=False):
    """`data` of an activation call: the monitor trigger of one workflow. `id` is the id that
    every call after `create()` takes."""

    id: str
    workflow: Dict[str, Any]  # name, version, owner_org
    enabled: bool
    status: WorkflowActivationStatus
    pause_reason: str
    daily_cap: Optional[int]
    options: Dict[str, Any]
    blocks: List[Dict[str, Any]]
    today: Dict[str, Any]  # day (UTC), events, started, failed_missing_input, capped
    last_runs: List[Dict[str, Any]]
    warnings: List[Dict[str, str]]  # for example code "near_step_limit": the workflow has 80% or more of the 100-step limit
    estimate: Dict[str, Any]  # create only
    diff: Dict[str, Any]  # after a version move
    webhook_secret: str  # shown once, when webhook_url is set or changed
    consecutive_failures: int
    created_by_key_id: str
    created_at: str
    updated_at: str
    needs_allow_publish: bool
    needs_allow_ultrasearch: bool


class WorkflowSuggestion(TypedDict, total=False):
    """One item of `suggestions` in the answer of validate, save and fork. A hint, never an error.
    Dismiss one with `definitions.set_layout(..., dismissed={"<step>:<code>": "<inputs_key>"})`."""

    code: str  # for example "verify_suggested"
    step: str
    shape: str
    message: str
    inputs_key: str
    fix: Dict[str, Any]


WorkflowConflictStatus = Literal["resolved", "kept_both", "removed", "open"]
WorkflowConflictDecision = Literal["adopt", "keep_both", "remove", "open_question"]
WorkflowConflictConfidence = Literal["high", "medium", "low"]


class WorkflowConflictSource(TypedDict):
    """A passage that a conflict rests on (`sources` of a side, or `evidence`). A checkpoint read
    cuts each `quote` to a short text and ends a cut quote with an ellipsis."""

    alias: Optional[int]
    title: Optional[str]
    url: Optional[str]
    quote: str
    origin: Literal["primary", "secondary", "unknown"]
    as_of: Optional[str]


class _WorkflowConflictSideRequired(TypedDict):
    report: str  # the step that holds the report
    claim_id: str
    text: Optional[str]
    sources: List[WorkflowConflictSource]


class WorkflowConflictSide(_WorkflowConflictSideRequired, total=False):
    """One side of a conflict: a claim of one report."""

    item: str  # for a for-each step: the item key
    unit: str  # for a for-each step: the id of the report of the item
    chosen: bool  # only for an adopt decision that names one side


class WorkflowConflictSecondCheck(TypedDict, total=False):
    verdict: Literal["approve", "reject", "cannot_tell"]
    note: Optional[str]
    quote_verified: bool  # absent when not checked


class _WorkflowConflictEditRequired(TypedDict):
    report: str
    kind: Literal["exact", "open_question", "reword"]
    from_version: Optional[str]
    to_version: Optional[str]
    changed: int


class WorkflowConflictEdit(_WorkflowConflictEditRequired, total=False):
    """An edit that the verify step made for a conflict."""

    item: str
    unit: str


class _WorkflowConflictUnappliedRequired(TypedDict):
    report: str
    reason: str


class WorkflowConflictUnapplied(_WorkflowConflictUnappliedRequired, total=False):
    """An edit that the verify step could not apply (the conflict is then `open`)."""

    item: str
    unit: str


class WorkflowConflict(TypedDict):
    """One item of `data["conflicts"]` from `runs.conflicts()` (and of a checkpoint read)."""

    id: str
    step: str
    topic: str
    status: WorkflowConflictStatus
    decision: WorkflowConflictDecision
    value: Optional[str]
    confidence: WorkflowConflictConfidence
    reason: str
    question: Optional[str]
    sides: List[WorkflowConflictSide]
    evidence: List[WorkflowConflictSource]  # passages that belong to no side
    second_check: Optional[WorkflowConflictSecondCheck]
    edits: List[WorkflowConflictEdit]
    unapplied: List[WorkflowConflictUnapplied]


class WorkflowConflictSummary(TypedDict):
    """`conflict_summary`: the number of conflicts for each status."""

    resolved: int
    kept_both: int
    removed: int
    open: int


class WorkflowConflictsPage(TypedDict, total=False):
    """`data` of `runs.conflicts()`."""

    step: str
    attempt: int
    conflicts: List[WorkflowConflict]
    conflict_summary: WorkflowConflictSummary
    total: int
    next_cursor: Optional[str]
    conflicts_available: bool
    conflicts_unavailable_reason: str  # "not_recorded" or "step_not_finished"; only when not available


class WorkflowCheckpointConflicts(TypedDict, total=False):
    """Fields that a checkpoint read adds for the verify step that it reviews."""

    conflicts: List[WorkflowConflict]  # each quote is cut short
    conflict_summary: WorkflowConflictSummary
    conflicts_total: int
    conflicts_available: bool
    conflicts_unavailable_reason: str


class WorkflowActivationTestResult(TypedDict, total=False):
    """`data` of `activations.test()`: the run that the test started and the activation."""

    run_id: str
    activation: WorkflowActivation


class WorkflowActivationEvent(TypedDict, total=False):
    """One row of `data["events"]` of `activations.events()`: a match and what the trigger did with it."""

    alert_id: str
    block_id: str
    status: WorkflowActivationEventStatus
    run_id: Optional[str]
    merged_into: Optional[str]
    missing_inputs: List[str]
    reason: Optional[str]
    item: Dict[str, Any]  # title, url, source, published_at (no text)
    test: bool
    created_at: str
    updated_at: str


class WorkflowDefinition(TypedDict, total=False):
    """A graph workflow definition."""

    name: str
    version: int
    description: str
    inputs: Dict[str, WorkflowInputDef]
    modules: Dict[str, Dict[str, Any]]
    steps: Dict[str, WorkflowStep]
    loops: Dict[str, WorkflowLoop]
    triggers: Dict[str, WorkflowTriggerBlock]  # monitor trigger blocks (1 to 5)
    outputs: List[Union[str, Dict[str, str]]]
    catalogue: Dict[str, Any]
    client_data: Dict[str, Any]  # your own JSON object. The server keeps it and returns it as it is.


class WorkflowEstimate(TypedDict, total=False):
    """`data["estimate"]` of `runs.estimate()`. It gives credits (`min`, `max`) and USD
    (`usd`). `usd` is absent on an older server. The numbers are provisional."""

    currency: str
    min: float
    max: float
    usd: Dict[str, float]  # {"min": ..., "max": ...}
    stub: bool
    note: str
    # One row for each for-each step: {"step", "mode", "max_children", "min", "max", "usd", "note"}.
    # `min` counts one item and `max` counts all `max_items`.
    for_each: List[Dict[str, Any]]
    # One row for each loop: {"id", "max_rounds", "steps", "min", "max", "usd", "note"}.
    loops: List[Dict[str, Any]]


class WorkflowRunCost(TypedDict, total=False):
    """`data["cost"]` of a run. It gives USD and credits. The credit fields are absent on an older server."""

    children_usd: float
    children_credits: float
    workflow_charge: Dict[str, Any]  # {"label", "usd", "credits"?, "provisional"?}
    edits: Dict[str, Any]
    total_usd: float
    total_credits: float


class WorkflowRunTrigger(TypedDict, total=False):
    """`trigger` of a run: `kind` is "manual" (a person or an API call) or "schedule".
    A scheduled run has `schedule_id` and, unless it came from run-now, `slot` (the planned fire time)."""

    kind: Literal["manual", "schedule"]
    schedule_id: str
    slot: str


class WorkflowRunWebhookPayload(TypedDict, total=False):
    """The body of a run webhook. `event` is workflow_run.awaiting_input, .completed, .failed or .cancelled.
    `schedule_id` is set only for a run that a schedule started. The request is signed in the
    `X-Webhook-Signature` header (over `{timestamp}.{body}`, with `X-Webhook-Timestamp`) with the
    `webhook_secret` of the run, or of the schedule for a scheduled run."""

    event: str
    run_id: str
    workflow: Dict[str, Any]
    status: WorkflowRunStatus
    reason: Optional[str]
    as_of: Any
    created_at: str
    updated_at: str
    cost: WorkflowRunCost
    schedule_id: str
    checkpoints: List[Dict[str, Any]]  # workflow_run.awaiting_input
    errors: List[Dict[str, Any]]  # workflow_run.failed


WorkflowScheduleStatus = Literal["active", "paused", "paused_failures", "paused_credits", "paused_definition"]
WorkflowMissedPolicy = Literal["skip", "run_once"]


class WorkflowSchedule(TypedDict, total=False):
    """A schedule, as `data` of `schedules.get()` (the rows of `schedules.list()` have the same fields).
    `trigger` is `{"kind": "schedule", "cadence": {...}, "timezone": "..."}` or `{"kind": "manual"}`.
    `last_runs` holds the 5 newest runs: `{"run_id", "slot", "source"}`."""

    id: str
    name: str
    workflow: Dict[str, Any]  # {"name", "version", "owner_org"}
    inputs: Dict[str, Any]
    options: Dict[str, Any]
    trigger: Dict[str, Any]
    status: WorkflowScheduleStatus
    pause_reason: str
    missed_policy: WorkflowMissedPolicy
    next_run_at: Optional[str]
    last_fire_at: Optional[str]
    last_outcome: Optional[str]
    last_error: Optional[str]
    last_runs: List[Dict[str, Any]]
    consecutive_failures: int
    consecutive_skips: int
    needs_allow_publish: bool
    needs_allow_ultrasearch: bool
    next_fires: List[str]
    webhook_secret: str  # only in the answer of a create, or of an update with a new `webhook_url`; shown once
    created_at: str
    updated_at: str


class WorkflowApiResponse(BaseModel):
    """Result of a graph workflow call.

    On success `data` holds the parsed JSON body. On failure `error`, `code`,
    `fields` and `details` hold the error body (`{ error, code, fields?,
    details? }`). `status_code` is the HTTP status. `headers` holds the response
    headers.

    Header values are also in their own fields: `retry_after` (seconds; sent on
    every 429, on a run that is not over, and on a run delete that goes on),
    `etag` (a run read) and `idempotent_replayed` (True when an
    `Idempotency-Key` call returned the earlier result and started nothing).
    `id` and `next_cursor` read `data["id"]` and `data["next_cursor"]`.
    """

    success: bool
    status_code: Optional[int] = None
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    code: Optional[str] = None
    fields: Optional[List[Dict[str, Any]]] = None
    details: Optional[Dict[str, Any]] = None
    headers: Optional[Dict[str, str]] = None
    retry_after: Optional[float] = None
    etag: Optional[str] = None
    idempotent_replayed: Optional[bool] = None

    @property
    def id(self) -> Optional[str]:
        """`data["id"]`: the id of the object that the call returned (None when it has none)."""
        value = (self.data or {}).get("id")
        return value if isinstance(value, str) else None

    @property
    def next_cursor(self) -> Optional[str]:
        """`data["next_cursor"]` of a list: pass it as `cursor` to read the next page. None on the last page."""
        value = (self.data or {}).get("next_cursor")
        return value if isinstance(value, str) else None

    @property
    def not_modified(self) -> bool:
        """True for a 304 answer to a call with `if_none_match`: the thing has not changed."""
        return self.status_code == 304


class WorkflowFileResponse(BaseModel):
    """A file a workflow output step built."""

    success: bool
    status_code: Optional[int] = None
    content: Optional[bytes] = None
    content_type: Optional[str] = None
    filename: Optional[str] = None
    sha256: Optional[str] = None
    error: Optional[str] = None
    code: Optional[str] = None


WorkflowForkReview = Literal["reuse", "ask"]


class WorkflowForkPlan(TypedDict, total=False):
    """`data` of `runs.fork_preview()`: which steps a fork reuses and which it runs again."""

    from_run: Dict[str, Any]
    target: Dict[str, Any]
    source_inputs: Dict[str, Any]
    changed_inputs: List[str]
    as_of: str
    plan_digest: str  # pass it to `runs.fork()` to start exactly this plan
    create_available: bool
    create_blocked: Optional[Dict[str, Any]]
    counts: Dict[str, int]
    steps: List[Dict[str, Any]]
    removed: List[Dict[str, Any]]
    consents_needed: List[str]


class WorkflowRunShare(TypedDict, total=False):
    """`data` of `runs.get_share()` and `runs.set_share()`: the public read-only link of a run."""

    run_id: str
    public: bool
    token: Optional[str]
    url: Optional[str]
    shared_at: Optional[str]


class WorkflowTaskLocation(TypedDict, total=False):
    """`data` of `runs.find_task()`: the run and step that made a task. It has no `id`."""

    task_id: str
    run_id: str
    step_id: str
    item: Optional[str]
    version: Optional[int]
    report_url: Optional[str]
