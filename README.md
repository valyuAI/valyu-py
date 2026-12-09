# Valyu Python SDK

[![PyPI version](https://img.shields.io/pypi/v/valyu.svg)](https://pypi.org/project/valyu/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)

Search and research APIs built for AI agents. Access web and proprietary data sources through Search, extract content from URLs, generate grounded answers, and run multi-step research with DeepResearch - all through a single SDK.

[Documentation](https://docs.valyu.ai) | [API Reference](https://docs.valyu.ai/api-reference) | [Platform](https://platform.valyu.ai)

## Installation

```bash
pip install valyu
```

## Quick Start

```python
from valyu import Valyu

valyu = Valyu()  # uses VALYU_API_KEY env var

response = valyu.search(
    "latest advances in transformer architectures",
    max_num_results=5,
    search_type="all",
)

for result in response.results:
    print(result.title, result.url)
```

Get **$10 free credits** when you sign up at [platform.valyu.ai](https://platform.valyu.ai). No credit card required.

## APIs

### Search

Search across web and proprietary data sources with a single query.

```python
response = valyu.search(
    "CRISPR gene therapy clinical trials 2026",
    search_type="proprietary",                     # "all", "web", or "proprietary"
    max_num_results=10,                            # 1-20 results
    included_sources=["valyu/valyu-pubmed"],        # filter to specific sources
    include_abstracts=True,                         # search the full PubMed abstract corpus
    start_date="2026-01-01",                       # date filtering
    end_date="2026-12-31",
)
```

<details>
<summary>All search parameters</summary>

| Parameter | Type | Default | Description |
|---|---|---|---|
| `query` | `str` | required | Search query |
| `search_type` | `str` | `"all"` | `"all"`, `"web"`, or `"proprietary"` |
| `max_num_results` | `int` | `10` | Results to return (1-20) |
| `max_price` | `int` | `30` | Max price per thousand queries (CPM) |
| `relevance_threshold` | `float` | `0.5` | Min relevance score (0-1) |
| `included_sources` | `List[str]` | `None` | Sources to search |
| `excluded_sources` | `List[str]` | `None` | Sources to exclude |
| `start_date` | `str` | `None` | Start date (YYYY-MM-DD) |
| `end_date` | `str` | `None` | End date (YYYY-MM-DD) |
| `country_code` | `str` | `None` | Country filter (e.g. `"US"`, `"GB"`) |
| `response_length` | `str \| int` | `None` | `"short"`, `"medium"`, `"large"`, `"max"`, or character count |
| `include_abstracts` | `bool` | `False` | Search PubMed's complete abstract corpus instead of full-text papers |
| `include_image_links` | `bool` | `True` | When `False`, image markdown `![alt](url)` in result content becomes `[Image: alt]` and images with no alt text are removed |
| `category` | `str` | `None` | Category filter |
| `fast_mode` | `bool` | `False` | Faster results, shorter content |

</details>

### Contents

Extract clean, structured content from URLs. Supports sync (1-10 URLs) and async (up to 50 URLs) modes.

```python
# Basic extraction
response = valyu.contents(["https://arxiv.org/abs/2301.00001"])

# With AI summarization
response = valyu.contents(
    ["https://example.com/article"],
    summary=True,
    response_length="medium",
)

# Structured data extraction with JSON schema
response = valyu.contents(
    ["https://en.wikipedia.org/wiki/OpenAI"],
    summary={
        "type": "object",
        "properties": {
            "company_name": {"type": "string"},
            "founded_year": {"type": "integer"},
        },
    },
)

# Replace image links in the content with their alt text
response = valyu.contents(
    ["https://example.com/article"],
    include_image_links=False,   # ![alt](url) becomes [Image: alt]
)
```

The `include_image_links` option (default `True`) is also available on `valyu.search()`. When it is `False`, image markdown `![alt](url)` becomes `[Image: alt]`, and images with no alt text are removed.

### Answer

> **Deprecated.** The Answer API is deprecated (announced 2026-11-17) and stops working on 2026-12-17, when the endpoint returns HTTP 410. `valyu.answer()` still works until then but emits a `DeprecationWarning`. Use DeepResearch with `mode="instant"`, or `search()` plus your own LLM. See the [migration guide](https://docs.valyu.ai/api-reference/endpoint/answer#migrate-from-answer).

AI-generated answers grounded by Valyu's search. Supports streaming.

```python
response = valyu.answer(
    "What are the side effects of metformin?",
    search_type="proprietary",
    included_sources=["valyu/valyu-pubmed"],
)

print(response.contents)        # AI-generated answer
print(response.search_results)  # Source citations
```

### DeepResearch

Multi-step research agent that produces comprehensive reports with citations.

```python
# Start a research task
task = valyu.deepresearch.create(
    input="Compare CRISPR and base editing approaches for sickle cell disease",
    model="heavy",
    output_formats=["markdown", "pdf"],
)

# Wait for completion with progress
def on_progress(status):
    print(f"Step {status.progress.current_step}/{status.progress.total_steps}")

result = valyu.deepresearch.wait(task.deepresearch_id, on_progress=on_progress)

print(result.output)   # Markdown report
print(result.pdf_url)  # PDF download link
```

<details>
<summary>All DeepResearch methods</summary>

| Method | Description |
|---|---|
| `create(...)` | Start a new research task |
| `status(task_id)` | Get task status |
| `wait(task_id, ...)` | Poll until completion |
| `stream(task_id, ...)` | Stream real-time updates |
| `list(api_key_id, limit)` | List research tasks |
| `update(task_id, instruction)` | Add follow-up instruction |
| `cancel(task_id)` | Cancel a running task |
| `delete(task_id)` | Delete a task |
| `toggle_public(task_id, is_public)` | Toggle public access |
| `edit(task_id, instruction, ...)` | Edit a finished report or deliverable |
| `get_edit(task_id, edit_id)` | Get one edit |
| `list_edits(task_id)` | List a task's edits |
| `wait_for_edit(task_id, edit_id, ...)` | Poll until an edit finishes |
| `list_versions(task_id)` | List report versions |
| `restore_version(task_id, version)` | Restore an earlier version |

</details>

**Modes.** `mode` is one of `"instant"`, `"fast"`, `"standard"` (default), `"heavy"` or `"max"`. `"instant"` is the quickest and lowest-cost mode and typically finishes in under 30 seconds; it does not support `hitl` checkpoints and is not available for batches.

```python
task = valyu.deepresearch.create(query="What is the capital of Australia?", mode="instant")
result = valyu.deepresearch.wait(task.deepresearch_id)
```

**Ultrasearch.** Set `tools={"ultrasearch": True}` to let a task analyse structured datasets in depth. Pass `{"ultrasearch": {"max_usd": 2.0}}` to set your own spend cap in USD (`max_usd` must be greater than 0). `True` uses the default cap of $0.50. Ultrasearch works in `"heavy"` and `"max"` modes only. It does not work on a backtest task (`reference_date` in `search_params`, or `historical_cache` with an `end_date`). The API refuses these requests with a 400 error. Charges appear as ordinary lines in `cost_breakdown`.

```python
task = valyu.deepresearch.create(
    query="Compare US state unemployment rates since 2019",
    mode="heavy",
    tools={"ultrasearch": {"max_usd": 2.0}},
)
```

**Polling.** `status()`, `wait()` and `stream()` poll conditionally. When the server returns an `ETag`, the next poll for that task sends it as `If-None-Match`; a `304 Not Modified` reuses the previous response with no body transferred, and `on_progress` / stream progress callbacks are not repeated for a 304. When `poll_interval` is not set, `wait()` and `stream()` follow the server's `Retry-After` hint (clamped to 1-30 seconds, default 5); an explicit `poll_interval` always wins. Rate limits (429) and server errors (5xx) are retried with jittered exponential backoff. Servers that send no `ETag` are polled exactly as before.

#### Edit a finished report

Make small, targeted edits to a finished DeepResearch report or deliverable with a plain-language instruction. Untouched text stays exactly as it was, citations stay consistent, and every edit creates a new version you can restore.

```python
result = valyu.deepresearch.wait(task.deepresearch_id)

if result.editable:
    edit = valyu.deepresearch.edit(
        task.deepresearch_id,
        "Cut the executive summary to 3 bullets and add the Q3 revenue figure with its citation.",
        focus={"section": "Executive Summary", "scope": "strict"},
        base_version=result.version,
        wait_seconds=15,
    )
    if edit.success and edit.status == "running":
        edit = valyu.deepresearch.wait_for_edit(task.deepresearch_id, edit.edit_id)

    if edit.status == "applied":
        print(f"Version {edit.version}: {edit.summary}")
        updated = valyu.deepresearch.status(task.deepresearch_id)
    elif edit.status == "declined":
        print(edit.decline.code, edit.decline.suggestion)
    else:
        print(edit.error_code, edit.error)
```

- **Target.** Edits change the report by default. Pass `target={"kind": "deliverable", "deliverable_id": "f_01"}` to edit a deliverable file, using the `id` from the task's `deliverables`.
- **Focus.** `focus` (a `DeepResearchEditFocus` or dict) points the edit at a passage (`start_char`/`end_char` UTF-16 offsets into the version's `output`, `text`, `prefix`, `suffix`) or a `section` heading. `scope="strict"` rejects any change outside it; the default is `"prefer"`.
- **Citations.** `citations="stable"` (the default) keeps existing citation numbers; `"compact"` renumbers them by first appearance.
- **Concurrency.** Pass `base_version` (the `version` from `status()`) to fail with `edit.revision_conflict` instead of editing a report that changed since you read it. Pass `idempotency_key` so a retried request returns the same edit.
- **Outcomes.** A finished edit is `applied`, `declined` (a normal outcome with `decline.code`, for example `edit.out_of_evidence` or `edit.rewrite_requested`; start a new task for those) or `failed` (`error.code`, for example `edit.interrupted`). A rejected request has `success=False` and an `error_code` such as `edit.in_progress`, `edit.task_not_completed` or `focus.ambiguous` (with `candidates`).
- **Versions.** `list_versions(task_id)` lists every version (version 1 is the original), `status(task_id, version=N)` reads one, and `restore_version(task_id, N)` makes version N current again as a new version. No version is deleted.

Guide: https://docs.valyu.ai/guides/deepresearch-editing

### Batch

Run multiple DeepResearch tasks in parallel.

```python
batch = valyu.batch.create(
    name="Q1 Analysis",
    mode="fast",
    output_formats=["markdown"],
)

valyu.batch.add_tasks(batch.batch_id, tasks=[
    {"query": "Analyze recent SPAC performance"},
    {"query": "Review semiconductor supply chain trends"},
])

result = valyu.batch.wait_for_completion(
    batch.batch_id,
    on_progress=lambda b: print(f"{b.counts.completed}/{b.counts.total}"),
)
```

### Workflows

Graph workflows: a definition is data. It holds inputs and a graph of steps. The step kinds are research, verify, output, checkpoint, qa_gate and publish. Compile the definition, save it, then run it.

```python
definition = {
    "name": "company-brief",
    "inputs": {"company": {"type": "string", "max_length": 120}},
    "steps": {
        "R1": {"kind": "research", "mode": "fast", "query": "Profile {{inputs.company}}: business, owners, risks."},
        "V1": {"kind": "verify", "tier": "fast", "inputs": ["R1.report"]},  # the verify tier is set here, not per run
        "C1": {"kind": "checkpoint", "reviews": ["R1.report"]},
        "F1": {"kind": "output", "type": "docx", "program": "agent",
               "instructions": "A one-page brief. Plain tone.", "inputs": ["C1.R1.report"]},
    },
    "outputs": ["C1.R1.report", "F1.file"],
}
wf = valyu.workflows

# 1. Validate (free). A definition that does not compile gives ok=False, not an error.
check = wf.definitions.validate(definition)
for issue in check.data["errors"]:
    print(issue["code"], issue.get("step"), issue.get("path"), issue["message"])

# 2. Save the next version of the name. A refused save has code
#    "workflow_definition.invalid" and `error` lists each issue with its step and path.
saved = wf.definitions.save(definition)

# 3. Estimate (free). `inputs` can be partial. The estimate gives credits (`min`, `max`) and USD (`usd.min`, `usd.max`). It is provisional.
est = wf.runs.estimate("company-brief", inputs={"company": "Acme"})
print(est.data["estimate"], est.data["consents_needed"])

# 4. Start a run. This reserves spend. A repeat with the same key gives the same run.
run = wf.runs.start("company-brief", inputs={"company": "Acme"},
                    idempotency_key="company-brief-acme-1")
run_id = run.data["run_id"]

# 5. Poll. wait() returns when the run ends or waits at a checkpoint.
state = wf.runs.wait(run_id)

# 6. Review each checkpoint, then release it.
while state.success and state.data["status"] == "awaiting_input":
    for cp in state.data["pending_checkpoints"]:
        review = wf.runs.get_checkpoint(run_id, cp["id"])   # reviewed outputs, editable lists
        wf.runs.approve_checkpoint(run_id, cp["id"], revision=review.data["revision"])
    state = wf.runs.wait(run_id)

# 7. Read the result.
if state.data["status"] == "completed":
    report = wf.runs.step_report(run_id, "R1")
    brief = wf.runs.download_output(run_id, "F1")
    open("brief.docx", "wb").write(brief.content)
```

A definition can hold `client_data`, a JSON object of your own, at most 16,384 bytes. The server keeps it and returns it as it is, on save, get and fork.

A loop repeats a group of steps, at most 5 times, and stops early when a plain test on the data holds. Steps after the loop read the last round that ran as `<loop>.<step>.<output>`. `carry` gives each round what the round before made.

```python
definition = {
    "name": "suppliers",
    "inputs": {"part": {"type": "string"}},
    "steps": {
        "search": {
            "kind": "research",
            "query": "Find suppliers of {{inputs.part}}. The attached file lists the suppliers found so far. Add only new ones and return the merged list.",
            "output_schema": {"type": "object", "properties": {"suppliers": {
                "type": "array", "maxItems": 30, "items": {"type": "object", "properties": {"name": {"type": "string"}}}}}},
        },
        "summary": {"kind": "research", "query": "Summarise the suppliers.",
                    "inputs": [{"from": "find_suppliers.search.output_data"}]},
    },
    "loops": {
        "find_suppliers": {
            "steps": ["search"],
            "max_rounds": 4,
            "until": {"ref": "search.output_data", "path": "suppliers", "count_gte": 10},
            "carry": {"search": {"previous": "search.output_data"}},
        }
    },
    "outputs": ["summary.report"],
}
```

`carry[step]["previous"]` is one ref or a list of 1 to 3 refs with no repeat. A ref is `<step>.output_data` (data, a JSON file), `<step>.report` (the report of a research body step) or `<verify step>.findings` (what a verify step found, a JSON file with `corrections` and `open_questions`). To make a report better in each round, stop on a verify step and carry the report and its findings. Tell the step in its `query` what to do with the carried items. Round 1 gets nothing.

```python
definition = {
    "name": "market",
    "inputs": {"topic": {"type": "string"}},
    "steps": {
        "market": {
            "kind": "research",
            "query": "Size the market for {{inputs.topic}}. If a report and a findings file are attached, this is a repeat round. Correct each issue in the findings file with the source it names, and keep what the verify step confirmed.",
        },
        "note": {"kind": "output", "type": "pdf", "program": "agent", "inputs": ["loop1.market.report"]},
    },
    "loops": {
        "loop1": {
            "steps": ["market"],
            "max_rounds": 4,
            "until": {"verify": {"ref": "market.report", "tier": "standard"}},
            "carry": {"market": {"previous": ["market.report", "loop1_until.findings"]}},
        }
    },
    "outputs": ["note.file"],
}
```

A `pdf` output step (`program: "agent"`) lays out the bound reports as a PDF. It needs at least one report input, and `instructions` is optional (a request for a summary gives a short PDF). The file is `<step>.file`.

A run read has `loops` (`rounds_run`, `stop`, `value`). Each copy of a body step has `loop` (`id`, `step`, `round`, `of`), and a round that did not run has `status: "skipped"` and `skip_reason: "loop_condition_met"`.

To run a saved workflow on a schedule, create a schedule. It pins one version and uses fixed inputs. A schedule takes no `tier` (set it on each verify step) and no upload in `inputs`. If the workflow needs `allow_publish` or `allow_ultrasearch`, send it at create. A scheduled run has `trigger` with `kind: "schedule"`, `schedule_id` and `slot`. With `webhook_url`, each scheduled run sends its webhooks (the payload has `schedule_id`), signed with the secret of the schedule.

```python
trigger = {"kind": "schedule", "cadence": {"every": "week", "weekday": "mon", "at": "09:00"}, "timezone": "Europe/London"}
print(wf.schedules.preview(trigger=trigger).data["next_fires"])   # the next 5 fire times, nothing saved

sched = wf.schedules.create("company-brief", trigger, inputs={"company": "Acme"}, run_name="Acme brief {date}")
schedule_id = sched.data["id"]            # sched.data["next_run_at"] is the next fire

wf.schedules.update(schedule_id, webhook_url="https://example.com/hook")  # run webhooks; data["webhook_secret"] is shown once
wf.schedules.run_now(schedule_id)         # one run now; the timing does not change
wf.schedules.pause(schedule_id)           # pause, then resume
wf.schedules.resume(schedule_id)
wf.schedules.update(schedule_id, trigger={**trigger, "timezone": "UTC"})
wf.schedules.list(status="active")
wf.schedules.delete(schedule_id)
```

Every method returns a `WorkflowApiResponse`: `success`, `status_code`, `data`, and on failure `error`, `code`, `fields` and `details`. The `error` text holds the error code and each issue with its `step` and `path`. A failed call does not raise. Run statuses are `queued`, `running`, `awaiting_input`, `completed`, `failed` and `cancelled`. Prices are provisional and can change.

#### Task templates (deprecated)

The task template methods below keep working and emit a `DeprecationWarning`. Use the graph workflows above.

Templated DeepResearch starting points - curated by Valyu or created by your org - with typed `{variable}` placeholders and version history.

```python
# Browse curated workflows
catalog = valyu.workflows.list(scope="valyu", vertical="investment-banking")
for wf in catalog.workflows:
    print(wf.slug, "-", wf.title)

# Run one as a DeepResearch task
task = valyu.deepresearch.create(
    workflow_id="ib-company-profile",
    workflow_params={"company": "NVIDIA (NVDA)"},
)

result = valyu.deepresearch.wait(task.deepresearch_id)
print(result.output)
```

Create your own:

```python
valyu.workflows.create(
    slug="weekly-competitor-scan",
    title="Weekly Competitor Scan",
    version={
        "prompt": "Summarize the week's most important developments at {company}.",
        "strategy": "Prioritize primary sources: filings, press releases, earnings calls.",
        "report_format": "Bullet-point briefing, grouped by theme.",
        "variables": [{"key": "company", "label": "Company", "required": True}],
    },
)
```

<details>
<summary>All Workflows methods</summary>

| Method | Description |
|---|---|
| `list(vertical, scope, q, tags, limit, expand)` | List available workflows |
| `get(slug, version)` | Get a workflow's full template |
| `versions(slug)` | List a workflow's version history |
| `preview(slug, workflow_params, workflow_version)` | Resolve the template without creating a task |
| `create(slug, title, version, ...)` | Create an org workflow |
| `update(slug, ..., version, set_current)` | Update metadata and/or publish a new version |
| `delete(slug)` | Delete an org workflow |

</details>

### Data Sources

List available data sources programmatically.

```python
sources = valyu.datasources.list()
categories = valyu.datasources.categories()
```

## Authentication

```bash
export VALYU_API_KEY="your-api-key"
```

Or pass directly:

```python
valyu = Valyu(api_key="your-api-key")
```

## Type Safety

All request and response models use Pydantic v2:

```python
from valyu.types.response import SearchResult, SearchResponse
from valyu.types.contents import ContentsResponse
from valyu.types.answer import AnswerSuccessResponse
```

## Error Handling

```python
response = valyu.search("test")

if not response.success:
    print(f"Error: {response.error}")
    print(f"tx_id: {response.tx_id}")
```

Search, answer and DeepResearch responses may also carry non-fatal `warnings` (a list of `ResponseWarning` with `type`, `message` and optional `detail`), for example when a requested dataset isn't included in your plan and was skipped.

### Rate limits

A request that exceeds your plan's rate limit gets back HTTP 429. `search()`, `contents()`, `answer()`, `deepresearch.create()`, `batch.create()`, and `batch.add_tasks()` retry it automatically — a 429 means the request was never accepted or billed, so retrying is always safe. Each retry waits the amount of time the response asks for (capped at 60 seconds), up to `max_rate_limit_retries` attempts (default 2):

```python
valyu = Valyu(max_rate_limit_retries=5)  # default is 2; use 0 to disable retrying
```

If every retry is also rate limited, the call still returns its normal response model with `success=False`, plus a structured `rate_limit` field:

```python
response = valyu.search("test")

if response.rate_limit:
    print(f"Retry after: {response.rate_limit.retry_after}s")
    print(f"Plan: {response.rate_limit.plan}")
    print(f"Limit: {response.rate_limit.limit}")  # {"endpoint": ..., "requests_per_second": ...}
    print(f"Upgrade: {response.rate_limit.upgrade_url}")   # self-serve plans
    print(f"Contact: {response.rate_limit.contact_url}")   # enterprise plans, instead of upgrade_url
```

`rate_limit` is `None` for any other error. Older API responses that send only a generic rate-limit message leave `plan`/`limit`/`upgrade_url`/`contact_url` as `None` too — `retry_after` is always set.

The one method that raises on an HTTP error (`deepresearch.get_assets()`) raises a typed `RateLimitError` instead, carrying the same fields:

```python
from valyu import RateLimitError

try:
    data = valyu.deepresearch.get_assets(task_id, asset_id)
except RateLimitError as e:
    print(f"Rate limited, retry after {e.retry_after}s")
```

## Integrations

Valyu works with [LangChain](https://docs.valyu.ai), [OpenAI](https://docs.valyu.ai), [Anthropic](https://docs.valyu.ai), [MCP](https://docs.valyu.ai), and more. See [docs.valyu.ai](https://docs.valyu.ai) for integration guides.

## Links

- [Documentation](https://docs.valyu.ai)
- [Platform & API Keys](https://platform.valyu.ai)
- [Discord](https://discord.gg/valyu)
- [GitHub Issues](https://github.com/valyuAI/valyu-py/issues)

## License

MIT
