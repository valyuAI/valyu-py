"""
Files API client for the Valyu SDK (`/v1/files`): a library of files that you
upload once and use in many DeepResearch tasks and workflow runs.

    client.files.list / iter_all / upload / get / update_metadata /
                 download / content_url / delete

Every method returns a response model and never raises for an API error.

Visibility: the platform key of an organisation sees every file of the
organisation. Any other API key sees only the files that it uploaded. A file that
a key may not see is a 404 (`files.not_found`).

Use a file in a DeepResearch task with `files=[{"file_id": "file_...", "context": "..."}]`
(or `FileReference`). In a workflow run, a `file` input can be `{"file_id": "file_..."}`.
"""

import mimetypes
import os
import base64
from typing import Any, Dict, Iterator, Optional, Tuple, Union

import requests

from valyu._errors import error_message
from valyu.types.files import (
    FileContentResponse,
    FileContentUrlResponse,
    FileDeleteResponse,
    FileListResponse,
    FileResponse,
    LibraryFile,
)

# A JSON body is limited to 10 MB and base64 adds 33%, so a larger file goes to storage directly.
DIRECT_UPLOAD_THRESHOLD_BYTES = 7 * 1024 * 1024

def _json_object(response: Any) -> Optional[Dict[str, Any]]:
    try:
        data = response.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _failure(cls: Any, response: Any) -> Any:
    body = _json_object(response) or {}
    status = getattr(response, "status_code", None)
    headers = getattr(response, "headers", None) or {}
    retry_after = None
    raw = body.get("retry_after", headers.get("Retry-After"))
    try:
        retry_after = float(raw) if raw is not None else None
    except (TypeError, ValueError):
        retry_after = None
    details = {k: v for k, v in body.items() if k not in ("error", "code", "message")}
    return cls(
        success=False,
        status_code=status,
        error=error_message(body, status or 0),
        code=body.get("code") if isinstance(body.get("code"), str) else None,
        details=details or None,
        retry_after=retry_after,
    )


def _exception(cls: Any, exc: BaseException) -> Any:
    return cls(success=False, error=str(exc) or type(exc).__name__)


def _file(data: Any) -> Optional[LibraryFile]:
    if not isinstance(data, dict):
        return None
    try:
        return LibraryFile.model_validate(data)
    except Exception:
        return LibraryFile.model_construct(**data)


def _read(source: Union[str, "os.PathLike[str]", bytes, bytearray], filename: Optional[str]) -> Tuple[bytes, str]:
    if isinstance(source, (bytes, bytearray)):
        if not filename:
            raise ValueError("filename is required when you upload bytes")
        return bytes(source), filename
    path = os.fspath(source)
    with open(path, "rb") as f:
        return f.read(), filename or os.path.basename(path)


class FilesClient:
    """The file library (`valyu.files`)."""

    def __init__(self, parent: Any):
        self._parent = parent
        self._base_url = parent.base_url
        self._session = parent._session

    # -- helpers ---------------------------------------------------------

    def _timeout(self) -> Any:
        return getattr(self._parent, "_timeout", None)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        return self._session.request(
            method, f"{self._base_url}/files{path}", timeout=self._timeout(), **kwargs
        )

    @staticmethod
    def _check_id(file_id: Any) -> Optional[str]:
        if not isinstance(file_id, str) or not file_id or "/" in file_id or "?" in file_id:
            return "file_id must be a non-empty string"
        return None

    def _one_file(self, response: Any) -> FileResponse:
        if not response.ok:
            return _failure(FileResponse, response)
        data = _json_object(response)
        if data is None:
            return FileResponse(
                success=False,
                status_code=response.status_code,
                error=f"HTTP {response.status_code} response body is not a JSON object",
            )
        return FileResponse(success=True, status_code=response.status_code, file=_file(data))

    # -- library ---------------------------------------------------------

    def list(
        self,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> FileListResponse:
        """List files, newest first. One page per call.

        `limit` is 1 to 100. Pass `next_cursor` of the answer as `cursor` to read
        the next page. `metadata` keeps only files that have all of these
        key-value pairs (at most 4 pairs); it is sent as `metadata[key]=value`.
        Use `iter_all()` to read every page.
        """
        params: Dict[str, Any] = {}
        if limit is not None:
            params["limit"] = limit
        if cursor is not None:
            params["cursor"] = cursor
        for key, value in (metadata or {}).items():
            params[f"metadata[{key}]"] = value
        try:
            response = self._request("GET", "", params=params or None)
        except Exception as e:
            return _exception(FileListResponse, e)
        if not response.ok:
            return _failure(FileListResponse, response)
        data = _json_object(response)
        if data is None:
            return FileListResponse(
                success=False,
                status_code=response.status_code,
                error=f"HTTP {response.status_code} response body is not a JSON object",
            )
        items = data.get("files")
        nxt = data.get("next_cursor")
        return FileListResponse(
            success=True,
            status_code=response.status_code,
            files=[f for f in (_file(i) for i in items) if f is not None] if isinstance(items, list) else [],
            next_cursor=nxt if isinstance(nxt, str) else None,
        )

    def iter_all(
        self,
        limit: Optional[int] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> Iterator[LibraryFile]:
        """Yield every file, page by page. Raises `RuntimeError` if a page fails."""
        cursor: Optional[str] = None
        while True:
            page = self.list(limit=limit, cursor=cursor, metadata=metadata)
            if not page.success:
                raise RuntimeError(f"files.list failed: {page.error}")
            for f in page.files or []:
                yield f
            if not page.next_cursor:
                return
            cursor = page.next_cursor

    def upload(
        self,
        source: Union[str, "os.PathLike[str]", bytes, bytearray],
        filename: Optional[str] = None,
        media_type: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> FileResponse:
        """Add a file to the library. `source` is a path or `bytes`.

        A file up to about 7 MB is sent in one JSON request (`POST /v1/files`). A
        larger file is sent to storage directly (`POST /v1/files/uploads`, a PUT to
        the signed URL, then `.../complete`); the PUT carries no API key.
        `filename` is required for bytes. `media_type` is guessed from the name
        when you do not pass it. `metadata` has at most 16 string pairs; it
        replaces nothing (a new file) and you can filter `list()` with it.
        """
        try:
            content, name = _read(source, filename)
        except Exception as e:
            return _exception(FileResponse, e)
        mt = media_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        if metadata is not None and not isinstance(metadata, dict):
            return FileResponse(success=False, error="metadata must be a dict of string values")
        if len(content) <= DIRECT_UPLOAD_THRESHOLD_BYTES:
            return self._upload_inline(content, name, mt, metadata)
        return self._upload_direct(content, name, mt, metadata)

    def _upload_inline(self, content: bytes, name: str, mt: str, metadata: Optional[Dict[str, str]]) -> FileResponse:
        body: Dict[str, Any] = {
            "filename": name,
            "mediaType": mt,
            "data": f"data:{mt};base64,{base64.b64encode(content).decode('ascii')}",
        }
        if metadata is not None:
            body["metadata"] = metadata
        try:
            return self._one_file(self._request("POST", "", json=body))
        except Exception as e:
            return _exception(FileResponse, e)

    def _upload_direct(self, content: bytes, name: str, mt: str, metadata: Optional[Dict[str, str]]) -> FileResponse:
        body: Dict[str, Any] = {"filename": name, "mediaType": mt, "bytes": len(content)}
        if metadata is not None:
            body["metadata"] = metadata
        try:
            signed = self._request("POST", "/uploads", json=body)
            if not signed.ok:
                return _failure(FileResponse, signed)
            info = _json_object(signed) or {}
            url, upload_id = info.get("url"), info.get("upload_id")
            if not isinstance(url, str) or not isinstance(upload_id, str):
                return FileResponse(success=False, status_code=signed.status_code, error="The upload answer has no url or upload_id")
            # A plain request: the signed URL carries its own authorisation. Send exactly the
            # returned headers and nothing else (never the API key).
            put = requests.request(
                info.get("method") or "PUT",
                url,
                data=content,
                headers=dict(info.get("headers") or {}),
                timeout=self._timeout(),
            )
            if not put.ok:
                return FileResponse(success=False, status_code=put.status_code, error=f"Upload to storage failed: HTTP {put.status_code}")
            return self._one_file(self._request("POST", f"/uploads/{upload_id}/complete"))
        except Exception as e:
            return _exception(FileResponse, e)

    def get(self, file_id: str) -> FileResponse:
        """Read one file. The answer has `used_in_tasks` and `tasks` (task ids and attach times)."""
        bad = self._check_id(file_id)
        if bad:
            return FileResponse(success=False, error=bad)
        try:
            return self._one_file(self._request("GET", f"/{file_id}"))
        except Exception as e:
            return _exception(FileResponse, e)

    def update_metadata(self, file_id: str, metadata: Dict[str, str]) -> FileResponse:
        """Replace the whole metadata object of a file. Keys that you leave out are removed."""
        bad = self._check_id(file_id)
        if bad:
            return FileResponse(success=False, error=bad)
        if not isinstance(metadata, dict):
            return FileResponse(success=False, error="metadata must be a dict of string values")
        try:
            return self._one_file(self._request("PATCH", f"/{file_id}", json={"metadata": metadata}))
        except Exception as e:
            return _exception(FileResponse, e)

    def content_url(self, file_id: str, inline: bool = False) -> FileContentUrlResponse:
        """Get a presigned URL of the file (valid for about 60 seconds), without reading the bytes.

        `inline=True` asks for in-browser display; the API honours it for images and PDF only.
        """
        bad = self._check_id(file_id)
        if bad:
            return FileContentUrlResponse(success=False, error=bad)
        try:
            response = self._request(
                "GET", f"/{file_id}/content", params={"inline": "1"} if inline else None, allow_redirects=False
            )
        except Exception as e:
            return _exception(FileContentUrlResponse, e)
        if response.status_code in (301, 302, 303, 307, 308):
            url = (getattr(response, "headers", None) or {}).get("Location")
            if isinstance(url, str) and url:
                return FileContentUrlResponse(success=True, status_code=response.status_code, url=url)
            return FileContentUrlResponse(success=False, status_code=response.status_code, error="The redirect has no Location header")
        if response.ok:
            return FileContentUrlResponse(
                success=False,
                status_code=response.status_code,
                error="The API sent the bytes and no URL. Use download().",
            )
        return _failure(FileContentUrlResponse, response)

    def download(self, file_id: str, inline: bool = False) -> FileContentResponse:
        """Read the bytes of a file (`content`).

        The API answers with a redirect to storage. The SDK follows it with a plain
        request that does NOT carry your API key.
        """
        bad = self._check_id(file_id)
        if bad:
            return FileContentResponse(success=False, error=bad)
        try:
            response = self._request(
                "GET", f"/{file_id}/content", params={"inline": "1"} if inline else None, allow_redirects=False
            )
            if response.status_code in (301, 302, 303, 307, 308):
                url = (getattr(response, "headers", None) or {}).get("Location")
                if not isinstance(url, str) or not url:
                    return FileContentResponse(success=False, status_code=response.status_code, error="The redirect has no Location header")
                got = requests.get(url, timeout=self._timeout())
                if not got.ok:
                    return FileContentResponse(success=False, status_code=got.status_code, error=f"Download from storage failed: HTTP {got.status_code}")
                return FileContentResponse(success=True, status_code=got.status_code, content=got.content)
            if response.ok:  # no presigner (local run): the bytes come with the answer
                return FileContentResponse(success=True, status_code=response.status_code, content=response.content)
            return _failure(FileContentResponse, response)
        except Exception as e:
            return _exception(FileContentResponse, e)

    def delete(self, file_id: str) -> FileDeleteResponse:
        """Delete a file from the library. Tasks that already read it keep their copy."""
        bad = self._check_id(file_id)
        if bad:
            return FileDeleteResponse(success=False, error=bad)
        try:
            response = self._request("DELETE", f"/{file_id}")
        except Exception as e:
            return _exception(FileDeleteResponse, e)
        if not response.ok:
            return _failure(FileDeleteResponse, response)
        data = _json_object(response) or {}
        return FileDeleteResponse(
            success=True,
            status_code=response.status_code,
            file_id=data.get("file_id") if isinstance(data.get("file_id"), str) else file_id,
            deleted=data.get("deleted") if isinstance(data.get("deleted"), bool) else True,
        )
