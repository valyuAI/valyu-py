"""
Graph workflows for the Valyu SDK: definitions and runs.

A definition is data: typed inputs, optional modules and a graph of steps
(research, verify, output, qa_gate, checkpoint, publish). Save it, then run it.

    client.workflows.definitions   save / validate / list / get / versions /
                                   fork / share / delete / programs, and list_page /
                                   versions_page / fork_from and `.canonical` (the same
                                   routes on /definitions..., with paging)
    client.workflows.runs          estimate / start / get / wait / list / cancel / retry /
                                   fork_preview / fork / delete / findings / find_task /
                                   get_share / set_share /
                                   step_data / step_report / step_items /
                                   get_checkpoint / approve_checkpoint / download_output
    client.workflows.schedules     create / list / get / update / delete / pause / resume /
                                   run_now / preview
    client.workflows.activations   see valyu/workflows_activations_client.py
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


def _idem(key: Optional[str]) -> Optional[Dict[str, str]]:
    """The `Idempotency-Key` header, or None. A key is 8 to 128 characters."""
    return {"Idempotency-Key": key} if key else None


def _segment(value: str) -> str:
    """Refuse a path part that would change the route."""
    if not isinstance(value, str) or not value or "/" in value or "?" in value or "#" in value:
        raise ValueError(f"invalid path segment: {value!r}")
    return value


def _header(headers: Dict[str, Any], name: str) -> Optional[str]:
    """Read a response header without regard to case."""
    for key, value in headers.items():
        if isinstance(key, str) and key.lower() == name and value is not None:
            return str(value)
    return None


def _header_fields(headers: Dict[str, Any]) -> Dict[str, Any]:
    """`retry_after`, `etag` and `idempotent_replayed` of a response, when it has them."""
    out: Dict[str, Any] = {}
    retry_after = _header(headers, "retry-after")
    if retry_after is not None:
        try:
            out["retry_after"] = max(0.0, float(retry_after))
        except ValueError:
            pass  # an HTTP date: not read
    etag = _header(headers, "etag")
    if etag is not None:
        out["etag"] = etag
    replayed = _header(headers, "idempotent-replayed")
    if replayed is not None:
        out["idempotent_replayed"] = replayed.strip().lower() == "true"
    return out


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
            extra = _header_fields(hdrs)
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
                    **extra,
                )
            return WorkflowApiResponse(
                success=True,
                status_code=response.status_code,
                data=(data if isinstance(data, dict) else {"value": data}) if response.status_code != 304 else None,
                headers=hdrs,
                **extra,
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
        with `data["ok"] == False` and `data["errors"]`. The answer can have `suggestions`
        (`WorkflowSuggestion`): hints such as `verify_suggested`. They never block a save."""
        return self._call("POST", "/validate", json={"definition": definition})

    def save(
        self,
        definition: Union[WorkflowDefinition, Dict[str, Any]],
        base_version: Optional[int] = None,
        layout: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> WorkflowApiResponse:
        """Save the next version of a definition (the server sets `version`).
        The answer can have `warnings` and `suggestions` (`WorkflowSuggestion`).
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
        dismissed: Optional[Dict[str, str]] = None,
    ) -> WorkflowApiResponse:
        """Change the editor positions of steps. Does not change the compile digest.
        `dismissed` (`{"<step>:<code>": "<inputs_key>"}`) records the suggestions that you
        dismissed; `{}` clears them. The answer shows `dismissed`."""
        try:
            path = f"/{_segment(name)}/layout"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(
            "PUT", path, json=_drop_none({"layout": layout, "version": version, "dismissed": dismissed})
        )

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

    @property
    def canonical(self) -> "WorkflowDefinitionsCanonicalClient":
        """The same routes on their canonical paths, `/v1/workflows/definitions...`."""
        return WorkflowDefinitionsCanonicalClient(self._parent)

    def list_page(
        self,
        q: Optional[str] = None,
        scope: Optional[str] = None,
        owner_org: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List definitions on `GET /v1/workflows/definitions`, a page at a time. Read
        `data["definitions"]` and follow `data["next_cursor"]` (`response.next_cursor`).
        `limit` is 1 to 100 (default 25). Unlike `list()`, filters apply before the page is cut."""
        return self.canonical.list(q=q, scope=scope, owner_org=owner_org, limit=limit, cursor=cursor)

    def versions_page(
        self,
        name: str,
        owner_org: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the versions of one name on `GET /v1/workflows/definitions/{name}/versions`, a page
        at a time (`data["versions"]`, `data["next_cursor"]`). With no `limit`, every version."""
        return self.canonical.versions(name, owner_org=owner_org, limit=limit, cursor=cursor)

    def fork_from(
        self,
        name: str,
        owner_org: Optional[str] = None,
        version: Optional[int] = None,
        new_name: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Copy a shipped or forkable shared definition into your organisation, on
        `POST /v1/workflows/definitions/{name}/fork`. `name` is the source, `owner_org` its owner
        (default "valyu"). `fork()` does the same on the older route."""
        return self.canonical.fork(name, owner_org=owner_org, version=version, new_name=new_name)


class WorkflowDefinitionsCanonicalClient(_GraphBase):
    """The definitions routes on their canonical paths, `/v1/workflows/definitions...`.

    Reach it as `client.workflows.definitions.canonical`. Lists answer
    `{ definitions: [...], next_cursor }` (or `versions`), and a page is cut for you: pass
    `limit` (1 to 100) and follow `next_cursor` with `cursor`. Every row has `id`.
    The older `definitions.list()`, `get()` and the rest keep calling the old paths.
    """

    def _named(self, name: str, tail: str = "") -> str:
        return f"/definitions/{_segment(name)}{tail}"

    def _by_name(
        self,
        method: str,
        name: str,
        tail: str = "",
        *,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> WorkflowApiResponse:
        try:
            path = self._named(name, tail)
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(method, path, json=json, params=params)

    def list(
        self,
        q: Optional[str] = None,
        scope: Optional[str] = None,
        owner_org: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the definitions you can use: yours, the shipped ones and the ones that other
        organisations share with you. `data["definitions"]` is the page; `data["next_cursor"]`
        (also `response.next_cursor`) is None on the last page.

        Args:
            q: Match on name and description.
            scope: "all" (the default), "org" (yours) or "valyu" (shipped).
            owner_org: An organisation id or slug, or "valyu".
            limit: 1 to 100 (default 25).
            cursor: The `next_cursor` of the page before.
        """
        return self._call(
            "GET", "/definitions",
            params={"q": q, "scope": scope, "owner_org": owner_org, "limit": limit, "cursor": cursor},
        )

    def get(
        self, name: str, version: Optional[int] = None, owner_org: Optional[str] = None
    ) -> WorkflowApiResponse:
        """Read a definition (`id`, `name`, `version`, `owner_org`, `digest`, `definition`, `layout`).
        `owner_org` reads one that another organisation shares, or "valyu" a shipped one."""
        return self._by_name("GET", name, params={"version": version, "owner_org": owner_org})

    def versions(
        self,
        name: str,
        owner_org: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the versions of one name, oldest first (`data["versions"]`, `data["next_cursor"]`).
        With no `limit`, every version comes back."""
        return self._by_name(
            "GET", name, "/versions", params={"owner_org": owner_org, "limit": limit, "cursor": cursor}
        )

    def save(
        self,
        definition: Union[WorkflowDefinition, Dict[str, Any]],
        base_version: Optional[int] = None,
        layout: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> WorkflowApiResponse:
        """Save the next version of a definition (the server sets `version`). The answer has
        `id`, `name`, `version`, `digest`, `owner_org` and `warnings`. `base_version` makes a lost
        race a 409 `workflow_definition.version_conflict`."""
        return self._call(
            "POST", "/definitions",
            json=_drop_none({"definition": definition, "base_version": base_version, "layout": layout}),
        )

    def validate(self, definition: Union[WorkflowDefinition, Dict[str, Any]]) -> WorkflowApiResponse:
        """Compile a definition. Stores nothing. A bad definition is `success=True` with
        `data["ok"] == False` and `data["errors"]`."""
        return self._call("POST", "/definitions/validate", json={"definition": definition})

    def validate_triggers(
        self,
        definition: Optional[Union[WorkflowDefinition, Dict[str, Any]]] = None,
        name: Optional[str] = None,
        version: Optional[int] = None,
    ) -> WorkflowApiResponse:
        """Free preview of the monitor triggers of a definition. Give a `definition`, or the
        `name` (and `version`) of a saved one. Creates nothing."""
        return self._call(
            "POST", "/definitions/validate/triggers",
            json=_drop_none({"definition": definition, "name": name, "version": version}),
        )

    def set_layout(
        self,
        name: str,
        layout: Dict[str, Dict[str, float]],
        version: Optional[int] = None,
        dismissed: Optional[Dict[str, str]] = None,
    ) -> WorkflowApiResponse:
        """Change the editor positions of steps (`{step id: {x, y}}`) without a new version.
        `dismissed` (`{"<step>:<code>": "<inputs_key>"}`) records the suggestions that you
        dismissed; `{}` clears them. The answer shows `dismissed`."""
        return self._by_name(
            "PUT", name, "/layout", json=_drop_none({"layout": layout, "version": version, "dismissed": dismissed})
        )

    def share(self, name: str, orgs: List[str], forkable: Optional[bool] = None) -> WorkflowApiResponse:
        """Replace the list of organisations that can see and run a name. An empty list stops
        sharing. `forkable=True` also lets them copy it. The answer has `shared_with` and `forkable`."""
        return self._by_name("PUT", name, "/sharing", json=_drop_none({"orgs": orgs, "forkable": forkable}))

    def delete(self, name: str, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """Delete (soft) one of your own names: every version is hidden and the sharing stops.
        Past runs keep their own copy."""
        return self._by_name("DELETE", name, params={"owner_org": owner_org})

    def fork(
        self,
        name: str,
        owner_org: Optional[str] = None,
        version: Optional[int] = None,
        new_name: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Copy a shipped definition, or one that another organisation shares as forkable, into
        your organisation (201, version 1). `name` is the source. `owner_org` defaults to "valyu",
        `version` to the newest, `new_name` to the source name (a shipped name gets `-copy`)."""
        return self._by_name(
            "POST", name, "/fork",
            json=_drop_none({"owner_org": owner_org, "version": version, "new_name": new_name}),
        )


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
            headers=_idem(idempotency_key),
        )

    def get(self, run_id: str, if_none_match: Optional[str] = None) -> WorkflowApiResponse:
        """Read a run. `data["status"]` is queued, running, awaiting_input, completed,
        failed or cancelled. `data["pending_checkpoints"]` lists each checkpoint that
        waits for you. `data["cost"]` gives USD and credits. `data["trigger"]` says what started the run (`WorkflowRunTrigger`). `data["previous_run_id"]` is the run that a `previous_run` binding read, when the definition uses one. A completed run also has `outputs`.

        To poll cheaply, pass the `etag` of the last read as `if_none_match`. When nothing changed,
        the answer is a 304: `success` is True, `not_modified` is True and `data` is None.
        While a run is not over, `retry_after` (seconds) says how long to wait before the next read."""
        return self._with(
            "GET", run_id, "",
            headers={"If-None-Match": if_none_match} if if_none_match else None,
        )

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

        Each poll sends `If-None-Match` with the last `etag`, so an unchanged run costs a 304.
        A `Retry-After` from the API that is longer than `interval` is waited out.
        """
        deadline = time.monotonic() + timeout
        last: Optional[WorkflowApiResponse] = None
        while True:
            response = self.get(run_id, if_none_match=last.etag if last is not None else None)
            if response.not_modified and last is not None:
                response = last  # nothing changed: keep the last full read
            elif not response.success:
                return response
            else:
                last = response
            status = (response.data or {}).get("status")
            if status in _RUN_ENDED or (stop_at_checkpoint and status == "awaiting_input"):
                return response
            # The API says how long to wait (`Retry-After`); never poll faster than `interval`.
            pause = max(interval, response.retry_after or 0.0)
            if time.monotonic() + pause > deadline:
                return response
            time.sleep(pause)

    def list(
        self,
        status: Optional[str] = None,
        workflow: Optional[str] = None,
        q: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        terminal: Optional[bool] = None,
    ) -> WorkflowApiResponse:
        """List your runs, newest first (`limit` 1 to 100; follow `next_cursor`). `status` is one
        status or a comma list. `terminal=True` keeps only runs that are over. With a filter,
        `limit` counts the runs that match."""
        return self._call(
            "GET", "/runs",
            params={
                "status": status, "workflow": workflow, "q": q, "limit": limit, "cursor": cursor,
                "terminal": "true" if terminal else None,
            },
        )

    def cancel(self, run_id: str) -> WorkflowApiResponse:
        """Cancel a run."""
        return self._with("POST", run_id, "/cancel")

    def retry(
        self,
        run_id: str,
        steps: Optional[List[str]] = None,
        items: Optional[Dict[str, List[str]]] = None,
        idempotency_key: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Retry failed steps, or failed items of for-each steps (`items`: step id to item keys).
        This reserves spend. With `idempotency_key` (8 to 128 characters), a repeat call with the
        same key and request starts nothing and returns the run as it is (200,
        `response.idempotent_replayed` is True)."""
        return self._with(
            "POST", run_id, "/retry", json=_drop_none({"steps": steps, "items": items}),
            headers=_idem(idempotency_key),
        )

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

    def conflicts(
        self,
        run_id: str,
        step_id: str,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        status: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the conflicts that a verify step found and how it decided each one.

        Open conflicts come first. `limit` is 1 to 50 (default 25); follow `next_cursor`
        (`response.next_cursor`). `status` keeps only the conflicts with that status.
        `data` has `step`, `attempt`, `conflicts` (`WorkflowConflict`), `conflict_summary`
        (counts of all conflicts by status), `total` (the conflicts that match `status`),
        `next_cursor` and `conflicts_available`. When `conflicts_available` is False, the
        answer has `conflicts_unavailable_reason` (`not_recorded` or `step_not_finished`)."""
        return self._with(
            "GET", run_id, "/steps/{}/conflicts", seg=step_id,
            params={"limit": limit, "cursor": cursor, "status": status},
        )

    def get_checkpoint(self, run_id: str, checkpoint_id: str) -> WorkflowApiResponse:
        """Read a checkpoint: the reviewed outputs, the editable lists and the `revision`.
        The answer also has `conflicts`, `conflict_summary`, `conflicts_total`, `conflicts_available`
        and `conflicts_unavailable_reason` for the verify step that it reviews. A for-each step that
        has items is only under `item_steps` (not under `reviewed`)."""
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
        items: Optional[Dict[str, Any]] = None,
    ) -> WorkflowApiResponse:
        """Send the review of a checkpoint and release it (POST .../confirm).

        Args:
            revision: The `revision` of the checkpoint you read.
            outputs: Report edits: `{base: "<task_id>@<n>", report_markdown?, upload_id?}`.
            context: Extra context: `{name, text?, upload_id?}`.
            data: List edits: `{base, version_ref, rows}`. `base` is `<step>.output_data`, or the `ref` of the checkpoint read, unchanged. `rows` replace the whole list.
            note: A note for the record.
            items: Per-item review, only for a checkpoint that reviews a for-each step (the checkpoint read
                has `item_steps`, each with `items`, and each item has `key`, `status` and `decision`):
                `{"approve_all": True}` approves every done item that has no decision of its own, and
                `{"decisions": [{"step", "key", "decision": "approve" | "drop" | "edit", "base"?,
                "report_markdown"?, "data"?}]}` decides items one by one. For `edit`, `base` is the
                `version_ref` of the item that you read.
        """
        return self._with(
            "POST", run_id, "/checkpoints/{}/confirm", seg=checkpoint_id,
            json=_drop_none(
                {"revision": revision, "outputs": outputs, "context": context, "data": data, "items": items, "note": note}
            ),
        )

    def delete(self, run_id: str) -> WorkflowApiResponse:
        """Delete a finished run (completed, failed or cancelled). A 202 means the clean-up goes
        on: call again after `retry_after` seconds. A run that is still live is refused
        (`workflow_run.live`), and so is one that a fork holds (`task.held_by_fork`)."""
        return self._with("DELETE", run_id, "")

    def findings(self, run_id: str, step: str) -> WorkflowApiResponse:
        """Read what a verify step did: the report versions, the corrections and the open questions."""
        return self._with("GET", run_id, "/steps/{}/findings", seg=step)

    def find_task(self, task_id: str) -> WorkflowApiResponse:
        """Find the run and step of a task that a run made. `data` has `task_id`, `run_id`,
        `step_id`, `item`, `version` and `report_url`. It points at a run, so it has no `id`."""
        try:
            path = f"/tasks/{_segment(task_id)}"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call("GET", path)

    def get_share(self, run_id: str) -> WorkflowApiResponse:
        """Read the public link of a run: `public`, `token`, `url`, `shared_at`."""
        return self._with("GET", run_id, "/share")

    def set_share(self, run_id: str, public: bool) -> WorkflowApiResponse:
        """Turn the public read-only link of a run on or off. The answer is the same as `get_share()`."""
        return self._with("PUT", run_id, "/share", json={"public": public})

    def fork_preview(
        self,
        run_id: str,
        workflow: Optional[str] = None,
        inputs: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
        modules: Optional[Dict[str, bool]] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        force_rerun: Optional[List[str]] = None,
        review: Optional[str] = None,
        plan_digest: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Show which steps a fork of run `run_id` would reuse and which it would run again.
        Creates nothing and reserves no spend. `data` has `from_run`, `target`, `changed_inputs`,
        `plan_digest`, `create_available`, `create_blocked`, `counts`, `steps`, `removed` and
        `consents_needed`. Pass `plan_digest` to `fork()` to start exactly this plan.

        Args:
            run_id: The finished run to reuse steps of.
            workflow: The definition to run (default: the one of the source run).
            inputs: New inputs. A step whose inputs changed runs again.
            force_rerun: Step ids to run again even when they could be reused.
            review: "reuse" or "ask".
            plan_digest: The `plan_digest` of an earlier preview (the call fails if the plan changed).
        """
        return self._with(
            "POST", run_id, "/fork-preview",
            json=self._fork_body(
                workflow, inputs, version, owner_org, modules, None, allow_publish, allow_ultrasearch,
                None, None, force_rerun, review, plan_digest,
            ),
        )

    def fork(
        self,
        run_id: str,
        workflow: Optional[str] = None,
        inputs: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
        modules: Optional[Dict[str, bool]] = None,
        name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        mcp_credentials: Optional[Dict[str, Dict[str, Any]]] = None,
        webhook_url: Optional[str] = None,
        force_rerun: Optional[List[str]] = None,
        review: Optional[str] = None,
        plan_digest: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Start a new run that reuses the finished steps of run `run_id` and runs the others.
        The arguments are those of `start()` plus `force_rerun`, `review` and `plan_digest`
        (see `fork_preview()`). This reserves spend for the steps that run again only. The answer
        has `id`, `run_id`, `forked_from` and `fork`. With `idempotency_key` (8 to 128 characters),
        a repeat call starts nothing and returns the same run (`idempotent_replayed` is True)."""
        return self._with(
            "POST", run_id, "/fork",
            json=self._fork_body(
                workflow, inputs, version, owner_org, modules, name, allow_publish, allow_ultrasearch,
                mcp_credentials, webhook_url, force_rerun, review, plan_digest,
            ),
            headers=_idem(idempotency_key),
        )

    @staticmethod
    def _fork_body(
        workflow, inputs, version, owner_org, modules, name, allow_publish, allow_ultrasearch,
        mcp_credentials, webhook_url, force_rerun, review, plan_digest,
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
                "force_rerun": force_rerun,
                "review": review,
                "plan_digest": plan_digest,
            }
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
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowApiResponse:
        try:
            tail = tail.replace("{}", _segment(seg)) if seg is not None else tail
            path = f"/runs/{_segment(run_id)}{tail}"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(method, path, json=json, params=params, headers=headers)


_UNSET: Any = object()


class WorkflowSchedulesClient(_GraphBase):
    """Run a saved workflow on a schedule: create, read, change, pause, resume, run now, delete.

    A schedule runs one saved version of a workflow with fixed inputs. A schedule takes no
    `tier` and no upload in `inputs`.
    A step that needs `allow_publish` or `allow_ultrasearch` needs the consent at create.

    `webhook_url` makes each run of the schedule send its webhooks to that URL. The create, and an
    update with a new URL, return `data["webhook_secret"]` once: keep it. A read or a list never shows it.
    """

    def _path(self, schedule_id: str, tail: str = "") -> str:
        return f"/schedules/{_segment(schedule_id)}{tail}"

    @staticmethod
    def _options(
        modules: Optional[Dict[str, bool]],
        run_name: Optional[str],
        allow_publish: Optional[bool],
        allow_ultrasearch: Optional[bool],
        missed_policy: Optional[str],
    ) -> Dict[str, Any]:
        return {
            "modules": modules,
            "run_name": run_name,
            "allow_publish": allow_publish,
            "allow_ultrasearch": allow_ultrasearch,
            "missed_policy": missed_policy,
        }

    def preview(
        self,
        trigger: Optional[Dict[str, Any]] = None,
        cadence: Optional[Dict[str, Any]] = None,
        timezone: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """The next 5 fire times of a cadence. Saves nothing. Give `trigger`
        (`{"kind": "schedule", "cadence": {...}, "timezone": "Europe/London"}`) or `cadence` and
        `timezone`. `data["next_fires"]` lists ISO times."""
        return self._call(
            "POST", "/schedules/preview",
            json=_drop_none({"trigger": trigger, "cadence": cadence, "timezone": timezone}),
        )

    def create(
        self,
        workflow: str,
        trigger: Dict[str, Any],
        inputs: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
        name: Optional[str] = None,
        modules: Optional[Dict[str, bool]] = None,
        run_name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        missed_policy: Optional[str] = None,
        enabled: Optional[bool] = None,
        webhook_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Create a schedule. `trigger` is `{"kind": "schedule", "cadence": {"every": "day",
        "at": "09:00"}, "timezone": "Europe/London"}` (a cadence can also be
        `{"cron": "0 9 * * 1-5"}`) or `{"kind": "manual"}`. The schedule pins the version
        (the latest when you give none). `missed_policy` is "skip" (the default) or "run_once".
        `enabled=False` creates it paused. `data["next_fires"]` lists the next 5 fire times.
        `webhook_url` (HTTPS, at most 2000 characters) sends the run webhooks of each run that the schedule
        starts; the answer has `data["webhook_secret"]` once.
        An error uses the codes `workflow_schedule.invalid` (see `fields`),
        `workflow_schedule.monitor_conflict` and `workflow_schedule.limit_reached`.
        With `idempotency_key` (8 to 128 characters), a repeat call with the same request returns
        the same schedule (200, `idempotent_replayed` is True) and makes no second one."""
        body = _drop_none(
            {
                "workflow": workflow,
                "version": version,
                "owner_org": owner_org,
                "name": name,
                "inputs": inputs,
                "trigger": trigger,
                "enabled": enabled,
                "webhook_url": webhook_url,
                **self._options(modules, run_name, allow_publish, allow_ultrasearch, missed_policy),
            }
        )
        return self._call("POST", "/schedules", json=body, headers=_idem(idempotency_key))

    def list(
        self,
        status: Optional[str] = None,
        workflow: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List your schedules, newest first (`limit` 1 to 100; follow `next_cursor`).
        `status` is active, paused, paused_failures, paused_credits or paused_definition."""
        return self._call(
            "GET", "/schedules",
            params={"status": status, "workflow": workflow, "limit": limit, "cursor": cursor},
        )

    def get(self, schedule_id: str) -> WorkflowApiResponse:
        """Read a schedule. It has `status`, `next_run_at`, `last_runs` (the 5 newest),
        `needs_allow_publish` and `needs_allow_ultrasearch`."""
        try:
            return self._call("GET", self._path(schedule_id))
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))

    def update(
        self,
        schedule_id: str,
        name: Optional[str] = None,
        version: Optional[int] = None,
        inputs: Optional[Dict[str, Any]] = None,
        trigger: Optional[Dict[str, Any]] = None,
        modules: Optional[Dict[str, bool]] = None,
        run_name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        missed_policy: Optional[str] = None,
        webhook_url: Optional[str] = _UNSET,
    ) -> WorkflowApiResponse:
        """Change a schedule. Only the fields that you give change. The workflow of a
        schedule is fixed; a new `version` is the only change of definition.
        `webhook_url`: a new URL returns `data["webhook_secret"]` once (new runs use it; a run that
        already started keeps its old secret). The same URL again changes nothing and returns no secret.
        `webhook_url=None` removes the URL. Leave it out to keep it."""
        body = _drop_none(
            {
                "name": name,
                "version": version,
                "inputs": inputs,
                "trigger": trigger,
                **self._options(modules, run_name, allow_publish, allow_ultrasearch, missed_policy),
            }
        )
        if webhook_url is not _UNSET:
            body["webhook_url"] = webhook_url  # None is sent as null: it removes the URL
        try:
            return self._call("PATCH", self._path(schedule_id), json=body)
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))

    def pause(self, schedule_id: str) -> WorkflowApiResponse:
        """Pause a schedule. It stops firing until you resume it."""
        try:
            return self._call("POST", self._path(schedule_id, "/pause"))
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))

    def resume(self, schedule_id: str) -> WorkflowApiResponse:
        """Resume a paused schedule (also one that the API paused: see `pause_reason`).
        The API checks the pinned version, the inputs and the consents again."""
        try:
            return self._call("POST", self._path(schedule_id, "/resume"))
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))

    def run_now(self, schedule_id: str, idempotency_key: Optional[str] = None) -> WorkflowApiResponse:
        """Start one run now with the settings of the schedule. This reserves spend.
        The timing of the schedule does not change. `data["run_id"]` is the run.
        A repeat with the same `idempotency_key` (8 to 128 characters) returns the same run."""
        try:
            return self._call(
                "POST", self._path(schedule_id, "/run-now"),
                headers=_idem(idempotency_key),
            )
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))

    def delete(self, schedule_id: str) -> WorkflowApiResponse:
        """Delete a schedule. A run that it started is not affected."""
        try:
            return self._call("DELETE", self._path(schedule_id))
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))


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
