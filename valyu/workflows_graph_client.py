"""
Graph workflows for the Valyu SDK: definitions and runs.

A definition is data: typed inputs, optional modules and a graph of steps
(research, verify, output, qa_gate, checkpoint, publish). Save it, then run it.

    client.workflows.definitions   save / validate / list / get / versions /
                                   fork / share / delete / programs
    client.workflows.runs          estimate / start / get / wait / list / cancel / retry /
                                   step_data / step_report / step_items /
                                   get_checkpoint / approve_checkpoint / download_output
    client.workflows.sign_upload   sign a large file upload for a file input

Every method returns a `WorkflowApiResponse` (never raises for an API error).
On failure, `error` holds the message, the error code, and each issue with its
code, step and path. `code`, `fields` and `details` hold the raw error body.
"""

import base64
import warnings
import mimetypes
import os
import time
from typing import Any, Dict, List, Optional, Union

from valyu._errors import error_message
from valyu.types.workflows import (
    WorkflowApiResponse,
    WorkflowDefinition,
    WorkflowFileResponse,
)


_RUN_ENDED = ("completed", "failed", "cancelled")


def _drop_none(d: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _segment(value: str) -> str:
    """Refuse a path part that would change the route."""
    if not isinstance(value, str) or not value or "/" in value or "?" in value or "#" in value:
        raise ValueError(f"invalid path segment: {value!r}")
    return value


_MAX_ISSUES_IN_MESSAGE = 10


def _issue_text(item: Any) -> str:
    """One compile issue or field problem as one line: `code (step S, path a.b): message`."""
    if not isinstance(item, dict):
        return str(item)
    code = item.get("code")
    where = []
    if item.get("step"):
        where.append(f"step {item['step']}")
    path = item.get("path")
    if isinstance(path, list) and path:
        where.append("path " + ".".join(str(x) for x in path))
    elif item.get("field"):
        where.append(f"field {item['field']}")
    message = item.get("message") or ""
    head = f"{code} ({', '.join(where)})" if code and where else (code or ", ".join(where))
    return f"{head}: {message}" if head and message else (head or message)


def workflow_error_message(body: Dict[str, Any], status_code: int) -> str:
    """Build the `error` text of a failed call.

    The text holds the server message, the error code, and each issue with its
    code, step and path, so a caller can fix a definition from the text alone.
    The same data stays in `code`, `fields` and `details` of the response.
    """
    base = error_message(body, status_code)
    code = body.get("code") if isinstance(body.get("code"), str) else None
    lines: List[str] = []
    details = body.get("details") if isinstance(body.get("details"), dict) else {}
    for key in ("errors", "invalid_orgs"):
        for item in details.get(key) or []:
            lines.append(_issue_text(item))
    for item in body.get("fields") or []:
        lines.append(_issue_text(item))
    if "latest_version" in details:
        lines.append(f"latest_version {details['latest_version']}")
    extra = len(lines) - _MAX_ISSUES_IN_MESSAGE
    lines = lines[:_MAX_ISSUES_IN_MESSAGE]
    if extra > 0:
        lines.append(f"and {extra} more (see `details`)")
    text = f"{base} [{code}]" if code and code not in base else base
    return f"{text}: {'; '.join(lines)}" if lines else text


class _GraphBase:
    def __init__(self, parent):
        self._parent = parent
        self._base_url = parent.base_url
        self._session = parent._session

    def _url(self, path: str) -> str:
        return f"{self._base_url}/workflows{path}"

    def _call(
        self,
        method: str,
        path: str,
        *,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowApiResponse:
        try:
            response = self._session.request(
                method,
                self._url(path),
                json=json,
                params=_drop_none(params or {}) or None,
                headers=headers,
            )
            try:
                data = response.json()
            except Exception:
                data = {}
            hdrs = dict(getattr(response, "headers", {}) or {})
            if not response.ok:
                body = data if isinstance(data, dict) else {}
                return WorkflowApiResponse(
                    success=False,
                    status_code=response.status_code,
                    error=workflow_error_message(body, response.status_code),
                    code=body.get("code") if isinstance(body.get("code"), str) else None,
                    fields=body.get("fields") if isinstance(body.get("fields"), list) else None,
                    details=body.get("details") if isinstance(body.get("details"), dict) else None,
                    headers=hdrs,
                )
            return WorkflowApiResponse(
                success=True,
                status_code=response.status_code,
                data=data if isinstance(data, dict) else {"value": data},
                headers=hdrs,
            )
        except Exception as e:  # network error, bad path part
            return WorkflowApiResponse(success=False, error=str(e))


class WorkflowDefinitionsClient(_GraphBase):
    """Save, read, share and delete graph workflow definitions."""

    def list(
        self,
        kind: Optional[str] = "graph",
        scope: Optional[str] = None,
        q: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List graph definitions. `kind` is "graph" (the default) or "template".
        The API returns only the older template list when `kind` is missing, so the
        SDK sends "graph" unless you pass another value. `limit` cuts the template list only. With
        kind="graph", the API returns all graph rows and `next_cursor` is always None."""
        return self._call(
            "GET", "", params={"kind": kind, "scope": scope, "q": q, "limit": limit, "cursor": cursor}
        )

    def get(
        self,
        name: str,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Read a definition. `owner_org` reads a shared one, or "valyu" for a shipped one."""
        try:
            path = f"/{_segment(name)}"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call("GET", path, params={"version": version, "owner_org": owner_org})

    def versions(self, name: str, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """List the versions of one name."""
        try:
            path = f"/{_segment(name)}/versions"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call("GET", path, params={"owner_org": owner_org})

    def validate(self, definition: Union[WorkflowDefinition, Dict[str, Any]]) -> WorkflowApiResponse:
        """Compile a definition. Stores nothing. A bad definition is `success=True`
        with `data["ok"] == False` and `data["errors"]`."""
        return self._call("POST", "/validate", json={"definition": definition})

    def save(
        self,
        definition: Union[WorkflowDefinition, Dict[str, Any]],
        base_version: Optional[int] = None,
        layout: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> WorkflowApiResponse:
        """Save the next version of a definition (the server sets `version`).
        `base_version` makes a lost race a 409 `workflow_definition.version_conflict`."""
        return self._call(
            "POST",
            "",
            json=_drop_none({"definition": definition, "base_version": base_version, "layout": layout}),
        )

    # `create` is the same call as `save`: the first save makes version 1.
    create = save

    def set_layout(
        self,
        name: str,
        layout: Dict[str, Dict[str, float]],
        version: Optional[int] = None,
    ) -> WorkflowApiResponse:
        """Change the editor positions of steps. Does not change the compile digest."""
        try:
            path = f"/{_segment(name)}/layout"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call("PUT", path, json=_drop_none({"layout": layout, "version": version}))

    def fork(
        self,
        owner_org: str,
        name: str,
        version: int,
        new_name: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Copy a shipped ("valyu") or forkable shared definition into your organisation as version 1."""
        return self._call(
            "POST",
            "",
            json=_drop_none(
                {"forked_from": {"owner_org": owner_org, "name": name, "version": version}, "name": new_name}
            ),
        )

    def share(
        self,
        name: str,
        orgs: List[str],
        forkable: Optional[bool] = None,
    ) -> WorkflowApiResponse:
        """Replace the list of organisations that can see and run a name. An empty list stops sharing."""
        try:
            path = f"/{_segment(name)}/sharing"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call("PUT", path, json=_drop_none({"orgs": orgs, "forkable": forkable}))

    def delete(self, name: str) -> WorkflowApiResponse:
        """Delete (soft) one of your own names. Past runs keep their own copy."""
        try:
            path = f"/{_segment(name)}"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call("DELETE", path)

    def programs(self) -> WorkflowApiResponse:
        """List the programs an output step can use."""
        return self._call("GET", "/programs")


def _warn_run_tier(tier: Optional[str]) -> None:
    if tier is not None:
        warnings.warn(
            "tier is set on each verify step in the workflow; this argument is ignored",
            DeprecationWarning,
            stacklevel=3,
        )


class WorkflowRunsClient(_GraphBase):
    """Start and manage runs of graph workflows."""

    @staticmethod
    def _run_body(
        workflow: str,
        inputs: Optional[Dict[str, Any]],
        version: Optional[int],
        owner_org: Optional[str],
        modules: Optional[Dict[str, bool]],
        name: Optional[str],
        allow_publish: Optional[bool],
        allow_ultrasearch: Optional[bool],
        mcp_credentials: Optional[Dict[str, Dict[str, Any]]],
        webhook_url: Optional[str],
    ) -> Dict[str, Any]:
        return _drop_none(
            {
                "workflow": workflow,
                "version": version,
                "owner_org": owner_org,
                "inputs": inputs,
                "modules": modules,
                "name": name,
                "allow_publish": allow_publish,
                "allow_ultrasearch": allow_ultrasearch,
                "mcp_credentials": mcp_credentials,
                "webhook_url": webhook_url,
            }
        )

    def estimate(
        self,
        workflow: str,
        inputs: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
        modules: Optional[Dict[str, bool]] = None,
        tier: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
    ) -> WorkflowApiResponse:
        """Estimate a run. Creates nothing. `tier` is deprecated and ignored: set the tier on each verify step. Inputs may be partial; a missing consent
        is listed in `data["consents_needed"]`. `data["estimate"]` has `currency`
        (credits), `min` and `max`, and `usd` (`min` and `max`, on a newer server). The estimate is provisional."""
        _warn_run_tier(tier)
        return self._call(
            "POST",
            "/runs/estimate",
            json=self._run_body(
                workflow, inputs, version, owner_org, modules, None,
                allow_publish, allow_ultrasearch, None, None,
            ),
        )

    def start(
        self,
        workflow: str,
        inputs: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
        modules: Optional[Dict[str, bool]] = None,
        tier: Optional[str] = None,
        name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        mcp_credentials: Optional[Dict[str, Dict[str, Any]]] = None,
        webhook_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Start a run. This reserves spend. `workflow` is the name of a definition, or
        `<owner>/<name>`. `idempotency_key` (8 to 128 characters) makes a repeat call
        return the same run. A step with paid Ultrasearch needs `allow_ultrasearch=True`.
        A shared definition that can publish needs `allow_publish=True`.
        `tier` is deprecated and ignored: set the tier on each verify step."""
        _warn_run_tier(tier)
        return self._call(
            "POST",
            "/runs",
            json=self._run_body(
                workflow, inputs, version, owner_org, modules, name,
                allow_publish, allow_ultrasearch, mcp_credentials, webhook_url,
            ),
            headers={"Idempotency-Key": idempotency_key} if idempotency_key else None,
        )

    def get(self, run_id: str) -> WorkflowApiResponse:
        """Read a run. `data["status"]` is queued, running, awaiting_input, completed,
        failed or cancelled. `data["pending_checkpoints"]` lists each checkpoint that
        waits for you. `data["cost"]` gives USD and credits. A completed run also has `outputs`."""
        return self._with("GET", run_id, "")

    def wait(
        self,
        run_id: str,
        timeout: float = 3600.0,
        interval: float = 5.0,
        stop_at_checkpoint: bool = True,
    ) -> WorkflowApiResponse:
        """Poll `get()` until the run ends, or until it waits at a checkpoint.

        Stops when the status is completed, failed or cancelled, or awaiting_input
        (when `stop_at_checkpoint` is true), or when a call fails. After `timeout`
        seconds it returns the last response: read `data["status"]`.
        """
        deadline = time.monotonic() + timeout
        while True:
            response = self.get(run_id)
            if not response.success:
                return response
            status = (response.data or {}).get("status")
            if status in _RUN_ENDED or (stop_at_checkpoint and status == "awaiting_input"):
                return response
            if time.monotonic() + interval > deadline:
                return response
            time.sleep(interval)

    def list(
        self,
        status: Optional[str] = None,
        workflow: Optional[str] = None,
        q: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List your runs (`limit` 1 to 100; follow `next_cursor`)."""
        return self._call(
            "GET", "/runs",
            params={"status": status, "workflow": workflow, "q": q, "limit": limit, "cursor": cursor},
        )

    def cancel(self, run_id: str) -> WorkflowApiResponse:
        """Cancel a run."""
        return self._with("POST", run_id, "/cancel")

    def retry(
        self,
        run_id: str,
        steps: Optional[List[str]] = None,
        items: Optional[Dict[str, List[str]]] = None,
    ) -> WorkflowApiResponse:
        """Retry failed steps, or failed items of for-each steps (`items`: step id to item keys).
        This reserves spend."""
        return self._with("POST", run_id, "/retry", json=_drop_none({"steps": steps, "items": items}))

    def step_data(self, run_id: str, step: str, item: Optional[str] = None) -> WorkflowApiResponse:
        """Read the data object of a done step (or of one item with `item`)."""
        return self._with("GET", run_id, "/steps/{}/data", seg=step, params={"item": item})

    def step_report(
        self, run_id: str, step: str, item: Optional[str] = None, version: Optional[int] = None
    ) -> WorkflowApiResponse:
        """Read the report of a done research step (or of one item; an earlier `version`)."""
        return self._with(
            "GET", run_id, "/steps/{}/report", seg=step, params={"item": item, "version": version}
        )

    def step_items(
        self, run_id: str, step: str, limit: Optional[int] = None, cursor: Optional[str] = None
    ) -> WorkflowApiResponse:
        """List the items of a for-each step (`limit` 1 to 100; follow `next_cursor`)."""
        return self._with(
            "GET", run_id, "/steps/{}/items", seg=step, params={"limit": limit, "cursor": cursor}
        )

    def get_checkpoint(self, run_id: str, checkpoint_id: str) -> WorkflowApiResponse:
        """Read a checkpoint: the reviewed outputs, the editable lists and the `revision`."""
        return self._with("GET", run_id, "/checkpoints/{}", seg=checkpoint_id)

    def approve_checkpoint(
        self,
        run_id: str,
        checkpoint_id: str,
        revision: int,
        outputs: Optional[List[Dict[str, Any]]] = None,
        context: Optional[List[Dict[str, Any]]] = None,
        data: Optional[List[Dict[str, Any]]] = None,
        note: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Send the review of a checkpoint and release it (POST .../confirm).

        Args:
            revision: The `revision` of the checkpoint you read.
            outputs: Report edits: `{base: "<task_id>@<n>", report_markdown?, upload_id?}`.
            context: Extra context: `{name, text?, upload_id?}`.
            data: List edits: `{base, version_ref, rows}`. `base` is `<step>.output_data`, or the `ref` of the checkpoint read, unchanged. `rows` replace the whole list.
            note: A note for the record.
        """
        return self._with(
            "POST", run_id, "/checkpoints/{}/confirm", seg=checkpoint_id,
            json=_drop_none(
                {"revision": revision, "outputs": outputs, "context": context, "data": data, "note": note}
            ),
        )

    def download_output(self, run_id: str, step: str) -> WorkflowFileResponse:
        """Download the file an output step built."""
        try:
            url = self._url(f"/runs/{_segment(run_id)}/outputs/{_segment(step)}")
            response = self._session.get(url)
            if not response.ok:
                try:
                    body = response.json()
                except Exception:
                    body = {}
                return WorkflowFileResponse(
                    success=False,
                    status_code=response.status_code,
                    error=workflow_error_message(body if isinstance(body, dict) else {}, response.status_code),
                    code=body.get("code") if isinstance(body, dict) and isinstance(body.get("code"), str) else None,
                )
            disposition = response.headers.get("content-disposition", "")
            filename = None
            if 'filename="' in disposition:
                filename = disposition.split('filename="', 1)[1].split('"', 1)[0]
            return WorkflowFileResponse(
                success=True,
                status_code=response.status_code,
                content=response.content,
                content_type=response.headers.get("content-type"),
                filename=filename,
                sha256=response.headers.get("x-content-sha256"),
            )
        except Exception as e:
            return WorkflowFileResponse(success=False, error=str(e))

    def _with(
        self,
        method: str,
        run_id: str,
        tail: str,
        *,
        seg: Optional[str] = None,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> WorkflowApiResponse:
        try:
            tail = tail.replace("{}", _segment(seg)) if seg is not None else tail
            path = f"/runs/{_segment(run_id)}{tail}"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(method, path, json=json, params=params)


def file_input(
    path: str,
    media_type: Optional[str] = None,
    context: Optional[str] = None,
) -> Dict[str, Any]:
    """Read a local file as the value of a `file` input of a run (base64, in the request).

    About 6 MB of files in all fit one request. For a larger file use
    `workflows.upload_file()` and pass the returned `{"upload_id": ...}` instead.
    """
    mt = media_type or mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        raw = f.read()
    value: Dict[str, Any] = {
        "filename": os.path.basename(path),
        "mediaType": mt,
        "data": f"data:{mt};base64,{base64.b64encode(raw).decode('ascii')}",
    }
    if context:
        value["context"] = context
    return value
