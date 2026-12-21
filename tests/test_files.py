"""Tests for the Files API client (`valyu.files`) and file_id items in DeepResearch. HTTP is mocked."""

from unittest.mock import MagicMock, patch

from valyu import Valyu
from valyu.deepresearch_client import _validate_file_contexts
from valyu.files_client import DIRECT_UPLOAD_THRESHOLD_BYTES
from valyu.types.deepresearch import DeepResearchStatusResponse, FileAttachment
from valyu.types.files import FileReference

FILE_ID = "file_abcdefghi0123456789abcdef"
FILE = {
    "file_id": FILE_ID, "name": "a.txt", "media_type": "text/plain", "bytes": 5,
    "metadata": {"project": "q4"}, "created_at": "2026-12-21T10:00:00Z",
}


def _resp(status=200, body=None, headers=None, content=b""):
    r = MagicMock()
    r.status_code = status
    r.ok = status < 400
    r.json.return_value = body if body is not None else {}
    r.headers = headers or {}
    r.content = content
    return r


def _client(*responses):
    session = MagicMock()
    session.headers = {}
    session.request.side_effect = list(responses)
    v = Valyu(api_key="secret-key", base_url="https://api.example.com/v1", session=session)
    return v, session


def test_list_encodes_metadata_filters_and_cursor():
    v, s = _client(_resp(200, {"files": [FILE], "next_cursor": "c2"}))
    r = v.files.list(limit=10, cursor="c1", metadata={"project": "q4", "user_id": "u 1"})
    args, kw = s.request.call_args
    assert args == ("GET", "https://api.example.com/v1/files")
    assert kw["params"] == {"limit": 10, "cursor": "c1", "metadata[project]": "q4", "metadata[user_id]": "u 1"}
    assert r.success and r.next_cursor == "c2" and r.files[0].file_id == FILE_ID


def test_iter_all_follows_cursors():
    v, s = _client(
        _resp(200, {"files": [FILE], "next_cursor": "c2"}),
        _resp(200, {"files": [{**FILE, "file_id": "file_zzz"}], "next_cursor": None}),
    )
    ids = [f.file_id for f in v.files.iter_all()]
    assert ids == [FILE_ID, "file_zzz"]
    assert s.request.call_args_list[1][1]["params"] == {"cursor": "c2"}


def test_small_upload_is_inline_json():
    v, s = _client(_resp(201, FILE))
    r = v.files.upload(b"hello", filename="a.txt", metadata={"project": "q4"})
    assert s.request.call_count == 1
    args, kw = s.request.call_args
    assert args == ("POST", "https://api.example.com/v1/files")
    assert kw["json"] == {
        "filename": "a.txt", "mediaType": "text/plain",
        "data": "data:text/plain;base64,aGVsbG8=", "metadata": {"project": "q4"},
    }
    assert r.success and r.file.file_id == FILE_ID


def test_large_upload_goes_direct_with_exact_headers_and_no_api_key():
    big = b"x" * (DIRECT_UPLOAD_THRESHOLD_BYTES + 1)
    signed = {
        "upload_id": "up_1", "url": "https://s3.example.com/put?sig=1", "method": "PUT",
        "headers": {"content-type": "text/plain", "x-amz-meta-a": "b"}, "expires_at": "x",
    }
    v, s = _client(_resp(201, signed), _resp(201, FILE))
    with patch("valyu.files_client.requests.request", return_value=_resp(200)) as put:
        r = v.files.upload(big, filename="big.txt", media_type="text/plain")
    first = s.request.call_args_list[0]
    assert first[0] == ("POST", "https://api.example.com/v1/files/uploads")
    assert first[1]["json"] == {"filename": "big.txt", "mediaType": "text/plain", "bytes": len(big)}
    put_args, put_kw = put.call_args
    assert put_args == ("PUT", "https://s3.example.com/put?sig=1")
    assert put_kw["headers"] == {"content-type": "text/plain", "x-amz-meta-a": "b"}
    assert put_kw["data"] == big
    assert s.request.call_args_list[1][0] == ("POST", "https://api.example.com/v1/files/uploads/up_1/complete")
    assert r.success and r.file.file_id == FILE_ID


def test_download_follows_redirect_without_api_key():
    v, s = _client(_resp(302, headers={"Location": "https://s3.example.com/obj?sig=1"}))
    with patch("valyu.files_client.requests.get", return_value=_resp(200, content=b"hello")) as get:
        r = v.files.download(FILE_ID)
    assert s.request.call_args[1]["allow_redirects"] is False
    get_args, get_kw = get.call_args
    assert get_args == ("https://s3.example.com/obj?sig=1",)
    assert "headers" not in get_kw  # a plain request: no session headers, so no x-api-key
    assert r.success and r.content == b"hello"


def test_content_url_returns_location_only():
    v, s = _client(_resp(302, headers={"Location": "https://s3.example.com/obj"}))
    with patch("valyu.files_client.requests.get") as get:
        r = v.files.content_url(FILE_ID, inline=True)
    get.assert_not_called()
    assert s.request.call_args[1]["params"] == {"inline": "1"}
    assert r.success and r.url == "https://s3.example.com/obj"


def test_update_delete_get_and_errors():
    v, s = _client(
        _resp(200, FILE), _resp(200, {"file_id": FILE_ID, "deleted": True}),
        _resp(200, {**FILE, "used_in_tasks": 1, "tasks": [{"task_id": "t1", "attached_at": "x"}]}),
        _resp(404, {"error": "File not found", "code": "files.not_found"}),
        _resp(413, {"error": "Too large", "code": "attachment.too_large", "max_bytes": 5}),
    )
    r = v.files.update_metadata(FILE_ID, {"a": "b"})
    assert s.request.call_args[0][0] == "PATCH" and s.request.call_args[1]["json"] == {"metadata": {"a": "b"}}
    assert r.success
    assert v.files.delete(FILE_ID).deleted is True
    got = v.files.get(FILE_ID)
    assert got.file.used_in_tasks == 1 and got.file.tasks[0].task_id == "t1"
    nf = v.files.get("file_missing")
    assert not nf.success and nf.code == "files.not_found" and nf.status_code == 404
    big = v.files.upload(b"x", filename="x.txt")
    assert big.code == "attachment.too_large" and big.details == {"max_bytes": 5}


def test_file_id_item_is_accepted_in_deepresearch_files():
    assert _validate_file_contexts([{"file_id": FILE_ID, "context": "ok"}, FileReference(file_id=FILE_ID)]) is None
    assert "exceeds" in _validate_file_contexts([FileReference(file_id=FILE_ID, context="x" * 50_001)])
    assert FileReference(file_id=FILE_ID, context="c").model_dump(by_alias=True, exclude_none=True) == {
        "file_id": FILE_ID, "context": "c",
    }
    dumped = FileAttachment(data="d", filename="f", mediaType="text/plain", metadata={"k": "v"}).model_dump(
        by_alias=True, exclude_none=True
    )
    assert dumped["metadata"] == {"k": "v"}


def test_deepresearch_create_sends_file_id_item():
    session = MagicMock()
    session.headers = {}
    ok = _resp(200, {"success": True, "deepresearch_id": "t1", "status": "queued"})
    session.post.return_value = ok
    session.request.return_value = ok
    v = Valyu(api_key="k", base_url="https://api.example.com/v1", session=session)
    r = v.deepresearch.create(query="q", files=[{"file_id": FILE_ID, "context": "c"}, FileReference(file_id=FILE_ID)])
    sent = (session.post.call_args or session.request.call_args)[1]["json"]
    assert sent["files"] == [{"file_id": FILE_ID, "context": "c"}, {"file_id": FILE_ID}]
    assert r.success


def test_status_attachments_carry_file_id():
    r = DeepResearchStatusResponse.model_validate(
        {"success": True, "attachments": [{"id": "a_01", "file_id": FILE_ID, "filename": "a.txt", "media_type": "text/plain", "bytes": 5}]}
    )
    assert r.attachments[0].file_id == FILE_ID
