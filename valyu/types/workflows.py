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
WorkflowOutputType = Literal["xlsx", "csv", "docx", "pptx", "html", "json", "md"]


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
        "from": str,  # `<step>.output_data`
        "path": str,
        "key": str,
        "on_item_failure": Literal["continue", "fail_step"],
    },
    total=False,
)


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
    attach_inputs: List[str]
    type: WorkflowOutputType  # output step: the file type
    program: str  # output step: "agent" or "fixed:<name>@<version>"
    instructions: str  # output step, program "agent" only
    tables: Dict[str, Union[Literal["all"], List[str]]]  # output step, program "agent": per `<step>.research_data` ref
    brand_collection_id: str
    checks: List[str]  # qa_gate step
    reviews: List[str]  # checkpoint step
    visibility: str
    tier: WorkflowTier
    readthrough: bool


class WorkflowTriggerBlock(TypedDict, total=False):
    """A monitor trigger block of a definition (`triggers[<id>]`). It says what a monitor watches
    for. The API builds the extract schema from the workflow inputs."""

    kind: Literal["monitor"]
    label: str
    query: str  # 1 to 2,000 characters of fixed text
    sources: List[str]  # for example "arxiv", "pubmed", "biorxiv", "ap", "clinicaltrials"


WorkflowActivationStatus = Literal[
    "off",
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
    """`data` of an activation call: the monitor trigger of one workflow."""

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
    warnings: List[Dict[str, str]]
    estimate: Dict[str, Any]  # create only
    diff: Dict[str, Any]  # after a version move
    webhook_secret: str  # shown once, when webhook_url is set or changed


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
    inputs: Dict[str, Dict[str, Any]]
    modules: Dict[str, Dict[str, Any]]
    steps: Dict[str, WorkflowStep]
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


class WorkflowRunCost(TypedDict, total=False):
    """`data["cost"]` of a run. It gives USD and credits. The credit fields are absent on an older server."""

    children_usd: float
    children_credits: float
    workflow_charge: Dict[str, Any]  # {"label", "usd", "credits"?, "provisional"?}
    edits: Dict[str, Any]
    total_usd: float
    total_credits: float


class WorkflowApiResponse(BaseModel):
    """Result of a graph workflow call.

    On success `data` holds the parsed JSON body. On failure `error`, `code`,
    `fields` and `details` hold the error body (`{ error, code, fields?,
    details? }`). `status_code` is the HTTP status. `headers` holds the response
    headers.
    """

    success: bool
    status_code: Optional[int] = None
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    code: Optional[str] = None
    fields: Optional[List[Dict[str, Any]]] = None
    details: Optional[Dict[str, Any]] = None
    headers: Optional[Dict[str, str]] = None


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
