# Changelog

## 2.15.6

Files API. Existing methods and arguments work as before. The Files API must be live on your API host before you use these calls.

- New `files` resource on `Valyu`: `list(limit, cursor, metadata)`, `iter_all(limit, metadata)`, `upload(source, filename, media_type, metadata)`, `get`, `update_metadata` (replaces the whole object), `download`, `content_url` and `delete`. `upload()` sends a file up to about 7 MB in one request and a larger file straight to storage. `download()` does not send your API key to storage.
- `deepresearch.create()` `files` items can be `{"file_id": ..., "context": ...}` (new `FileReference`) as well as uploads. `FileAttachment` has `metadata`. A task status has typed `attachments` (with `file_id` for library files).
- New types: `LibraryFile`, `FileTaskUse`, `FileReference`, `FileResponse`, `FileListResponse`, `FileDeleteResponse`, `FileContentResponse`, `FileContentUrlResponse`.

## 2.15.5

Workflows catch up with the API. Existing methods and arguments work as before.

- New `workflows.runs.conflicts(run_id, step_id, limit=None, cursor=None, status=None)`: the conflicts that a verify step found and how it decided each one. It is paged (`limit` 1 to 50; read `response.next_cursor`). The answer has `conflicts`, `conflict_summary`, `total`, `conflicts_available` and, when not available, `conflicts_unavailable_reason`.
- A checkpoint read has `conflicts`, `conflict_summary`, `conflicts_total`, `conflicts_available` and `conflicts_unavailable_reason`. A run read has `conflict_summary` on verify steps. A for-each step that has items is only under `item_steps` of a checkpoint (not under `reviewed`).
- `definitions.validate()`, `save()` and `fork()` answers can have `suggestions`. `definitions.set_layout()` (also on `definitions.canonical`) takes `dismissed` to hide suggestions, and the answer shows `dismissed`.
- Activation status: a turned-off activation now reads as `paused` (`activations.off()` is the same as `pause()`). `off` stays in the `WorkflowActivationStatus` type for old records, and `status="off"` still works as a filter. An activation can have the warning `near_step_limit`.
- A workflow can have up to 100 steps (was 50).
- A task in `deepresearch.list()` can have `workflow_one_step`. `exclude_workflow_tasks` is documented.
- New types: `WorkflowSuggestion`, `WorkflowConflict` (with `WorkflowConflictSide`, `WorkflowConflictSource`, `WorkflowConflictSecondCheck`, `WorkflowConflictEdit`, `WorkflowConflictUnapplied`, `WorkflowConflictSummary` and the status, decision and confidence literals), `WorkflowConflictsPage`, `WorkflowCheckpointConflicts`.

## 2.15.4

- `search()` accepts a new `highlights` argument, on `Valyu` and `AsyncValyu`. Pass `True`, or an object with optional `max_characters` (integer, 500 to 25000) and `query` (string, up to 1000 characters). A result then has `highlights` (verbatim passages in page order) and `highlight_scores` (0 to 1, same order) and has no `content`. The SDK sends the field only when you set it. It returns an error response before any request is sent if the options are not valid, or if `highlights` is used with `fast_mode` or `url_only`.
- `SearchResult.content` is now optional, and `SearchResult` has the new optional fields `highlights` and `highlight_scores`. New exported `HighlightsConfig` type.
- Code that reads `result.content` should handle `None`: a result with highlights has no content.

## 2.15.3

- Workflows: the verify tier is set on each verify step in the workflow, not per run. The `tier` argument of `workflows.runs.start()` and `workflows.runs.estimate()` is deprecated. It is still accepted, it emits a `DeprecationWarning` and it is not sent.

## 2.15.2

Workflows catch up with the API. Existing methods, arguments and paths work as before; this release adds.

- New canonical definition routes (`/v1/workflows/definitions...`). `definitions.list_page()` lists a page at a time (`q`, `scope`, `owner_org`, `limit`, `cursor`; read `response.next_cursor`). `definitions.versions_page()` and `definitions.fork_from()` (copy a shipped or forkable definition; `POST .../definitions/{name}/fork`). `definitions.canonical` has `list`, `get`, `versions`, `save`, `validate`, `validate_triggers`, `set_layout`, `share`, `delete` and `fork` on the canonical paths. The older `definitions.list()`, `get()` and the rest still call the older paths.
- New run methods: `runs.fork_preview()` (free; which steps a fork reuses) and `runs.fork()` (`force_rerun`, `review`, `plan_digest`), `runs.delete()`, `runs.findings()`, `runs.find_task()` (the run and step of a task), `runs.get_share()` and `runs.set_share()`. `runs.list()` takes `terminal`.
- `idempotency_key` on `runs.fork()`, `runs.retry()` and `schedules.create()`, and on `activations.create()` and `activations.test()` (`runs.start()` has it already). A repeat returns the first result; `response.idempotent_replayed` is `True`.
- Monitor triggers: `workflows.activations` is new, by id (`/v1/workflows/activations/{id}`): `list`, `create`, `get`, `update`, `delete`, `on`, `off`, `pause`, `resume`, `diff`, `events`, `test` and `preview_triggers`. `pause()` and `resume()` are new with this release; the status `paused` means that you paused it. `test(id, sample, confirm=True, block=None, idempotency_key=None)` starts a real, paid run, so it needs `confirm=True`; the first call answers 202 and a repeat with the same key answers 200 (no `Idempotent-Replayed` header there). The answer is `{run_id, activation}` (`WorkflowActivationTestResult`). `update()` clears the daily cap with `daily_cap=None`. `WorkflowDefinition` has an optional `triggers` field. New types: `WorkflowTriggerBlock`, `WorkflowActivation`, `WorkflowActivationTestResult`, `WorkflowActivationEvent`, `WorkflowActivationStatus`, `WorkflowActivationEventStatus`.
- `WorkflowApiResponse` has `id`, `next_cursor`, `retry_after` (seconds; every 429, a run that is not over, a run delete that goes on), `etag`, `idempotent_replayed` and `not_modified`. `runs.get()` takes `if_none_match` (a 304 gives `not_modified=True` and `data=None`). `runs.wait()` polls with the ETag and waits out a `Retry-After` that is longer than `interval`.
- New types: `WorkflowForkPlan`, `WorkflowForkReview`, `WorkflowRunShare`, `WorkflowTaskLocation`.
- Schedules, loops and the pdf output (also in this release): `runs.approve_checkpoint()` takes `items` for per-item review of a for-each step: `{"approve_all": True}` or `{"decisions": [...]}`. New types `WorkflowInputDef` and `WorkflowListItem` (the `list` input type), `WorkflowPreviousRun` (`previous_run` on a research step), `WorkflowLoop`, `WorkflowLoopUntil`, `WorkflowLoopCarry`, `WorkflowRunLoopView` and `WorkflowStepLoopMark`. `deepresearch.list()` takes `exclude_workflow_tasks` (a newer server).
- New `workflows.schedules`: `create`, `list`, `get`, `update`, `delete`, `pause`, `resume`, `run_now` and `preview`. A schedule runs a saved workflow version with fixed inputs on a cadence (a fixed form or cron) in a time zone. `schedules.create()` and `update()` take `webhook_url`; each run that the schedule starts sends its webhooks to that URL, signed with the secret of the schedule (`data["webhook_secret"]` is shown once). New types `WorkflowSchedule`, `WorkflowScheduleStatus`, `WorkflowMissedPolicy`, `WorkflowRunTrigger` and `WorkflowRunWebhookPayload`.
- Loops: `carry[step]["previous"]` is one ref or a list of 1 to 3 refs (`<step>.output_data`, `<step>.report` or `<verify step>.findings`). A `pdf` output step (`program: "agent"`) lays out the bound reports as a PDF.
- The new definition, run, schedule and trigger routes are not on production until the API release is announced.

## 2.15.1

- Monitors work with every API key, including budget-capped keys. A monitor's charges count against the spend cap of the key that created it, so a capped key is the recommended way to bound what a monitor can spend.
- `create()` and `resume()` can return a 402 with `code` `"spend_cap_reached"` (raise the creating key's spend cap) or `"insufficient_credits"` (top up) when today's charge cannot be paid. The failure's `error` ends with the API's hint on what to do.
- `Monitor.paused_reason` and the `MonitorPausedReason` type name `"spend_cap_reached"` and `"insufficient_credits"` alongside `"subscription_required"`: the system pauses a running monitor when the creating key's cap or the organisation's balance cannot pay. `paused_reason` is `None` while the monitor is active and when you paused it yourself.
- Documents the `monitor.paused` webhook event, `{type, monitor_id, paused_reason, paused_at}`, sent once per pause.

## 2.15.0

- New Monitor API: `monitor.create`, `list`, `get`, `update`, `delete`, `test_webhook`, `rotate_webhook_secret`, and the shortcuts `pause(monitor_id)` and `resume(monitor_id)`. Alerts: `monitor.alerts.list` and `get`. Feedback: `monitor.feedback.submit`, `get`, `list` and `delete`. A monitor has three independent features, each `None` (off) by default: `digest` (batch matches into a digest, for example `digest={"every": "day", "at": "09:00", "timezone": "Europe/London"}`; off delivers each match as it happens), `deep_research` (a DeepResearch task per match or per digest run, for example `deep_research={"mode": "fast"}`, or `{}` for the defaults) and `extract`. On `update()`, `digest=None` and `deep_research=None` are sent as JSON null and turn the feature off. Each method returns a response model with `success` and `status_code`, and on failure `error`, `code`, `hint`, `retryable`, `request_id`, `field_errors`, `recovery` and, for a 429, `rate_limit`. `monitor.create()` retries a 429 like `search()`. When the API sends a `hint`, the failure's `error` ends with it.
- Monitor is available on every plan until 1 January 2027, billed in credits; from then it needs a subscription plan. From then, every Monitor call (`create()` and `resume()` included) returns a 403 `"subscription_required"` with `recovery["upgrade_url"]` for an organisation without one, and its monitors pause with `paused_reason` `"subscription_required"`.
- Creating a monitor, or turning research or JSON output on, needs an API key without a spend cap.
- A 2xx Monitor response is always `success=True`. If its body does not match the SDK's model, the fields are kept as sent, so the one-time `webhook_secret` from `create()`, `update()` or `rotate_webhook_secret()` is never lost.
- Monitor models keep fields the SDK does not name yet. `MonitorAlert` has `story_id`, and its `score` may be `None`. `test_webhook()` returns your receiver's answer as `receiver_status_code` and `receiver_error`.
- A monitor's JSON output schema is `monitor.extract.schema`, the same name as the API field.
- Requires `pydantic>=2.3.0` (was `>=2.0.0`).
- New `verify_monitor_webhook()` and `verify_monitor_webhook_headers()`. Both verify Standard Webhooks signatures (`webhook-id`, `webhook-timestamp`, `webhook-signature`, any of several space-separated signatures, secret with or without `whsec_`) and `X-Valyu-Signature`, reject a timestamp more than 5 minutes from now by default, sign the raw body bytes, and return `False` for any missing or malformed input instead of raising. `verify_monitor_webhook_headers()` takes the request headers as they are, matching names case-insensitively.
- `verify_contents_webhook()` also returns `False` instead of raising for missing values, non-ASCII header values and bodies that are not valid UTF-8, and verifies the raw body bytes.
- New exported types: `Monitor`, `MonitorDigest`, `MonitorDeepResearch` (`mode`, `query`, `settings`), `MonitorDigestConfig`, `MonitorDeepResearchConfig`, `MonitorAlert`, `MonitorAlertItem`, `MonitorFeedback`, `MonitorFieldError`, the response models, and `MonitorSource`, `MonitorDigestEvery`, `MonitorMode` and `MonitorAlertStatus`. `Monitor.digest` and `Monitor.deep_research` are `None` when the feature is off. The string aliases also accept values added to the API later.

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
