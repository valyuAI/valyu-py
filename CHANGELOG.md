# Changelog

## 2.14.6

- Workflow loops: `carry[step]["previous"]` is one ref or a list of 1 to 3 refs with no repeat. A ref is `<step>.output_data`, `<step>.report` (the report of a research body step) or `<verify step>.findings` (what a verify step found, as a JSON file with `corrections` and `open_questions`). For a verify loop, carry `["<step>.report", "<loop>_until.findings"]`. `WorkflowLoopCarry.previous` is `Union[str, List[str]]`.
- Workflow output steps: `WorkflowOutputType` has `"pdf"`. A `pdf` output step (`program: "agent"`) lays out the bound reports as a PDF and needs at least one report input. `instructions` is optional for it. Read the file with the ref `<step>.file`.

## 2.14.5

- Workflow schedules: `schedules.create()` and `schedules.update()` take `webhook_url`. Each run that the schedule starts sends its webhooks to that URL, signed with the secret of the schedule. The create, and an update with a new URL, return `data["webhook_secret"]` once. `schedules.update(id, webhook_url=None)` removes the URL; leaving it out keeps it. A read or a list never shows the secret. New type `WorkflowRunWebhookPayload`; the payload of a scheduled run has `schedule_id`.
- Workflow loops: a definition can have `loops`. A loop repeats 1 to 5 steps, 2 to 5 rounds, and stops early on `until` (a test on `output_data`, or a verify step). `carry` passes the data of the round before. New types `WorkflowLoop`, `WorkflowLoopUntil`, `WorkflowLoopCarry`, `WorkflowRunLoopView` and `WorkflowStepLoopMark`. A run read has `loops`, each run step can have `loop` and `skip_reason`, and `WorkflowEstimate` has `loops`.

## 2.14.4

- `runs.approve_checkpoint()` takes `items` for per-item review of a for-each step: `{"approve_all": True}` or `{"decisions": [...]}` (approve, drop or edit each item). The checkpoint read has `item_steps` with each item's `key`, `status` and `decision`.
- New types: `WorkflowInputDef` and `WorkflowListItem` (the `list` input type, with `item` and `max_items`), `WorkflowPreviousRun` (`previous_run` on a research step), `WorkflowSuggestion`. `WorkflowStep.previous_run` is typed. `WorkflowForEach.from` can be `inputs.<name>`, and `path` is then left out. `WorkflowEstimate` has `for_each`.
- `definitions.set_layout()` takes `dismissed` (the suggestions that you dismissed). Validate and save answers can have `suggestions` (a newer server).
- `deepresearch.list()` takes `exclude_workflow_tasks` (a newer server).
- New `workflows.schedules`: `create`, `list`, `get`, `update`, `delete`, `pause`, `resume`, `run_now` and `preview`. A schedule runs a saved workflow version with fixed inputs on a cadence (a fixed form or cron) in a time zone. A schedule takes no `tier`, no `webhook_url` and no upload in `inputs`. New exported types `WorkflowSchedule`, `WorkflowScheduleStatus`, `WorkflowMissedPolicy` and `WorkflowRunTrigger` (the `trigger` of a run: `manual` or `schedule`).
- Workflows: the verify tier is set on each verify step in the workflow, not per run. The `tier` argument of `workflows.runs.start()` and `workflows.runs.estimate()` is deprecated. It is still accepted, it emits a `DeprecationWarning` and it is not sent.

## 2.14.3

- New graph workflows API: `workflows.definitions` and `workflows.runs`. Definitions: `list`, `get`, `versions`, `validate`, `save` (also `create`), `set_layout`, `fork`, `share`, `delete` and `programs`. Runs: `estimate`, `start`, `get`, `wait` (poll until the run ends or waits at a checkpoint), `list`, `cancel`, `retry` (by step or by for-each item), `step_data`, `step_report`, `step_items`, `get_checkpoint`, `approve_checkpoint` and `download_output`. For file inputs: `workflows.sign_upload()`, `workflows.upload_file()` and `workflows.file_input()`. Each method returns a `WorkflowApiResponse` with `success`, `status_code`, `data`, and on failure `error`, `code`, `fields` and `details`. The `error` text holds the error code and each issue with its code, step and path, for example `ref_old_form (step F1, path steps.F1.inputs.0)`.
- New exported types: `WorkflowApiResponse`, `WorkflowFileResponse`, `WorkflowDefinition`, `WorkflowStep`, `WorkflowStepBinding`, `WorkflowStepSettings`, `WorkflowCustomAgent`, `WorkflowForEach`, `WorkflowIssue`, `WorkflowRunStatus` and `WorkflowStepStatus`. All methods also take plain dicts.
- `WorkflowDefinition` has an optional `client_data` object. The SDK sends and returns it as it is.
- Deprecated: the task template methods `workflows.list()`, `get()`, `versions()`, `preview()`, `create()`, `update()` and `delete()`. They keep working and emit a `DeprecationWarning` that names the new method. There is no removal date yet.
- The new workflows API is not on production until the release is announced.

## 2.14.2

- DeepResearch: new `tools.ultrasearch` option on `deepresearch.create()`. Pass `True` for the default spend cap, or `{"max_usd": <number greater than 0>}` to set the cap in USD. It works in `heavy` and `max` modes only. It is refused on a backtest task. The SDK sends only `tools.ultrasearch`, and only when you set it. A non-positive or non-finite `max_usd` returns an error response before any request is sent. New exported `UltrasearchConfig` type in `valyu.types`.
- DeepResearch responses: new typed fields `structured_report`, `sources[].locations`, `error_message` and `ignored_fields`. Image `image_type` accepts `attachment`. `chart_type` accepts `stacked` and `slope`. Deliverables can carry `filename`, `bytes`, `attempts` and `summary`. Cost line items also accept `credits`, `source` and `rows`. New `is_retryable_error()` and `RETRYABLE_ERROR_CODES`. Unknown values in these fields no longer fail the parse.
- Response types no longer expose internal fields. `DeliverableResult.s3_key`, `DeepResearchSource.org_id`, `doc_id` and `source_id`, and `DeepResearchBatch.organisation_id`, `api_key_id` and `credit_id` are removed. The SDK also drops these keys if a response still carries them.
- `deepresearch.create()` now emits a `DeprecationWarning` when `mode` or `model` is `"lite"`. The SDK still sends `"standard"` for it. Use `"standard"` or `"fast"`.
- The `model` argument of `deepresearch.create()`, `batch.create()` and `batch.create_and_run()` is deprecated. Use `mode`. Passing `model` emits a `DeprecationWarning`, and the SDK sends its value as `mode` only.
- `batch.create()` accepts an optional `tasks` argument, so you can create a batch with its tasks in one call.

## 2.14.1

- `deepresearch.status()`: `version` is keyword-only, so `status(task_id, version=2)` is the only way to read a version. Before, `status(task_id, 2)` set `max_attempts` and returned the current report. Calls that pass `max_attempts` positionally work as before.

## 2.14.0

- DeepResearch report editing. Make small, targeted edits to a finished DeepResearch report or deliverable with a plain-language instruction. Untouched text stays exactly as it was, citations stay consistent, and every edit creates a new version you can restore.
- New methods on `deepresearch`: `edit(task_id, instruction, target=None, focus=None, base_version=None, citations=None, wait_seconds=None, idempotency_key=None)`, `get_edit(task_id, edit_id)`, `list_edits(task_id)`, `wait_for_edit(task_id, edit_id, poll_interval=None, max_wait_time=600)`, `list_versions(task_id)` and `restore_version(task_id, version)`. `edit()` sends only the fields you set, and `idempotency_key` as the `Idempotency-Key` header.
- `status()` accepts `version` to read an earlier version of an edited report. Each version is cached separately for conditional polling.
- Status responses gain `editable`, `version`, `version_count`, `revised_at`, `active_edit` and `is_latest`, and a failed status request carries `error_code`.
- New exported types: `DeepResearchEdit`, `DeepResearchEditResponse`, `DeepResearchEditListResponse`, `DeepResearchEditStatus`, `DeepResearchEditTarget`, `DeepResearchEditFocus`, `DeepResearchEditDecline`, `DeepResearchEditError`, `DeepResearchFocusCandidate`, `DeepResearchVersion`, `DeepResearchVersionListResponse` and `DeepResearchVersionRestoreResponse`.
- A rejected edit request returns `success=False` with `error_code` (for example `edit.in_progress`, `edit.revision_conflict` or `focus.ambiguous`) and, for an ambiguous focus, `candidates`. A declined edit is `success=True` with `status="declined"` and `decline`.

## 2.13.9

- DeepResearch deliverables accept the types `html` and `json`. Results with these types parse as before.
- `Deliverable` gains `json_schema` (sent as `schema`) for `type="json"`: a JSON Schema the produced file must validate against. Without it, the file has the default shape `{title, as_of, summary, key_findings, tables, sources}`.

## 2.13.8

- Deprecation: the Answer API stops working on 2026-12-17, when the endpoint returns HTTP 410. `answer()` still works as before, but now emits a `DeprecationWarning` on each call. Use DeepResearch with `mode="instant"`, or `search()` plus your own LLM. Migration guide: https://docs.valyu.ai/api-reference/endpoint/answer#migrate-from-answer

## 2.13.7

- DeepResearch status responses gain optional fields: `cost_credits`, `cost_breakdown_credits`, `cost_detail` (new `DeepResearchCostDetail` type), `pending_deliverables`, `research_output_formats` and `error_code`. `images[]` gain `chart_kind`, and `created_at` on images and deliverables is optional.
- `cost_breakdown` accepts the keys `datasets`, `x_search`, `browse`, `ocr`, `urls` and `other_tools`, and keeps unknown extra numeric keys.
- Parsing is tolerant: an unknown `image_type`, `chart_type`, deliverable `type` or `status` stays a plain string, and a missing optional field no longer fails the response.
- `deepresearch.create()` accepts an optional `skills` list. The SDK sends it only when you set it.
- `cost_breakdown` also parses the v2 form of the object: `datasets` as a list of lines, plus `base_usd`, `tools`, `total_usd`, `base_credits` and `total_credits`. The number form still parses.
- Batch create responses accept any `output_formats` string, for example `structured_report`. Before, a newer format failed validation. The call then returned `success=False`, but the API created the batch.
- `batches.list()`: the docstring now says that `limit` is 1 to 100. Without `limit`, the API applies its default page size.

## 2.13.6

- Successful contents results gain `final_url`: the page the request ended on, when the URL redirected to a different page (for example a closed job posting that redirects to the careers page). `None` when there was no redirect. A change of scheme, host case, `www.`, trailing slash or fragment is not a different page.

## 2.13.5

- DeepResearch: new `cover_art` option on `deepresearch.create()`, a cover picture for one report. It replaces the brand kit's cover art on the report PDF and PDF deliverable, and works without a kit. Pass a `CoverArt` or dict (`kind`, `data` or `url`, `filename`, `mediaType`), raw image `bytes`, or a file path (read and base64-encoded). PNG or JPEG, at most 2 MB, 800 px or more on the short side. A picture that cannot be used does not fail the task; the response `warnings` include `cover_art_not_used`.
- DeepResearch: `brand_collection_id` accepts `"none"` to opt a task out of your organization's default kit. New exported `CoverArt` type.

## 2.13.4

- Successful contents results gain `http_status`. It is `404` when the page returned 404 but its body is a real page (`status` is `"success"` and the page is billed). It is `None` for a normal page.

## 2.13.3

- New `max_age` argument for `contents()` (sync and async client): the oldest cached copy of a page, in seconds, that you accept. `0` forces a live crawl. Use an integer from 0 to 2592000 (30 days). Omit it for the default cache policy. The SDK sends `max_age` only when you set it. It also works with async jobs.
- Successful contents results gain `cache_state` (`"hit"`, `"miss"` or `"stale"`) and `crawled_at` (ISO 8601 capture time, or `None`).
- A result for a page that returns 404 (`status` `"not_found"`, `error` `"Page not found (404)"`) now parses. Before, the response model accepted only `"failed"` for a URL that was not extracted.

## 2.13.2

- New `warnings` field on `SearchResponse`, `AnswerSuccessResponse`, `AnswerStreamChunk` (metadata chunk), `DeepResearchCreateResponse` and `DeepResearchStatusResponse`: a list of `ResponseWarning` (`type`, `message`, optional `detail`), importable as `from valyu import ResponseWarning`. `type` is an open string, not an enum. Older responses that send plain-string warnings become `ResponseWarning(type="warning", message=...)`, and a malformed entry is dropped instead of failing the response. `None` when the API sends none.

## 2.13.1

- New `RateLimitError`, importable as `from valyu import RateLimitError`.
- A 429 (rate limited) response now carries structured detail. A new `rate_limit` field holds it on `SearchResponse`, `ContentsResponse`, `AnswerErrorResponse`/`AnswerStreamChunk`, `DeepResearchCreateResponse`, `BatchCreateResponse`, and `BatchAddTasksResponse`. Its fields are `retry_after`, `plan`, `limit` (`endpoint`, `requests_per_second`), `upgrade_url`, and `contact_url`. Older servers that still send only the generic 429 message leave these fields `None`. Reading `error`/`success` does not change.
- `search()`, `contents()`, `answer()`, `deepresearch.create()`, `batch.create()`, and `batch.add_tasks()` now automatically retry a 429. Each retry honors the response's own retry hint, capped at 60 seconds. A new `max_rate_limit_retries` constructor option controls this (default 2, `0` disables it). A 429 means the request was never accepted or billed, so retrying it is always safe.
- `deepresearch.get_assets()` raises `RateLimitError` (with the same structured detail) instead of a generic `requests.HTTPError` when the download is rate limited.
- Search and Contents: new optional `include_image_links` parameter (default `True`). When `False`, image markdown `![alt](url)` in result content becomes `[Image: alt]` (the URL is removed and the alt text is kept), and images with no alt text are removed. The SDK sends the field only when it is `False`.

## 2.13.0

- DeepResearch: new `"instant"` mode (`DeepResearchMode.INSTANT`), the quickest and lowest-cost mode. It does not support `hitl` checkpoints and is not available for batches.
- DeepResearch: create and status responses expose `research_mode`. When a response carries `research_mode` but no `mode`, `mode` is filled from it, so `status.mode` reads `"instant"` for an instant task.
- DeepResearch: a status response that does not match the SDK's model now fails immediately with `success=False` and the validation message. Previously it was retried as a network error, and `wait()` kept polling until `max_wait_time`.
- DeepResearch: a successful create always returns `deepresearch_id`. A field that does not match the SDK's model is dropped instead of turning the response into `success=False`, which invited a retry that created and billed a second task.
- DeepResearch: `wait(on_interaction=...)` calls the callback once per interaction and waits the normal poll interval after responding. Previously it re-polled immediately and could call the callback, and submit a response, again for the same interaction.
- Batch and Workflows: a `success` key in a response body no longer fails the call with a duplicate-argument `TypeError`.
- Response parsing tolerates values newer than the SDK: an unknown task or batch status, mode, interaction type, `output_type` or output format is kept as a plain string instead of failing the whole response. Known values still parse to their enum members.

## 2.12.4

- DeepResearch: `files[].context` limit raised from 10,000 to 50,000 characters per file, with a new 100,000-character limit on the combined context across all files in a request.

## 2.12.3

- DeepResearch: conditional status polling. `status()`, `wait()` and `stream()` send the last `ETag` as `If-None-Match` and reuse the cached response on `304 Not Modified`. Servers that send no `ETag` are polled exactly as before.
- DeepResearch: `wait()` and `stream()` follow the server's `Retry-After` hint when no `poll_interval` is given (clamped to 1-30 seconds, default 5); `poll_interval` now defaults to `None` and an explicit value always wins.
- DeepResearch: a `Retry-After` on a 429/503 lengthens the jittered exponential backoff.
- DeepResearch: `on_progress` and stream progress callbacks are not repeated for a poll answered 304 Not Modified.
