"""Types for the Files API (`/v1/files`)."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class FileTaskUse(BaseModel):
    """One DeepResearch task that attached a library file."""

    model_config = ConfigDict(extra="allow")

    task_id: str
    attached_at: Optional[str] = None


class LibraryFile(BaseModel):
    """A file in the library.

    `used_in_tasks` is the number of tasks that attached the file (it is set by
    `files.get()` and `files.list()`). `tasks` is set by `files.get()` only.
    """

    model_config = ConfigDict(extra="allow")

    file_id: str
    name: str
    media_type: str
    bytes: int
    metadata: Dict[str, str] = Field(default_factory=dict)
    created_at: Optional[str] = None
    used_in_tasks: Optional[int] = None
    tasks: Optional[List[FileTaskUse]] = None


class FilesBaseResponse(BaseModel):
    """Common envelope. A failed call has `success=False` and never raises.

    `code` is the API error code (for example `files.not_found`). `details` has
    the other fields of the error body (for example `max_bytes`).
    """

    success: bool
    status_code: Optional[int] = None
    error: Optional[str] = None
    code: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    retry_after: Optional[float] = None


class FileResponse(FilesBaseResponse):
    """Answer of upload, get and update_metadata."""

    file: Optional[LibraryFile] = None


class FileListResponse(FilesBaseResponse):
    """One page of `files.list()`. Pass `next_cursor` as `cursor` to read the next page."""

    files: Optional[List[LibraryFile]] = None
    next_cursor: Optional[str] = None


class FileDeleteResponse(FilesBaseResponse):
    """Answer of `files.delete()`."""

    file_id: Optional[str] = None
    deleted: Optional[bool] = None


class FileContentResponse(FilesBaseResponse):
    """Answer of `files.download()`: the bytes of the file in `content`."""

    content: Optional[bytes] = None


class FileContentUrlResponse(FilesBaseResponse):
    """Answer of `files.content_url()`: a presigned URL, valid for about 60 seconds.

    Do not send your API key to this URL.
    """

    url: Optional[str] = None


class FileReference(BaseModel):
    """Use a file of the library in a DeepResearch task (`files=[...]`).

    The task reads the stored file. The caller needs no new upload.
    """

    model_config = ConfigDict(populate_by_name=True)

    file_id: str = Field(..., description="Id of a library file (`file_...`)")
    context: Optional[str] = Field(
        default=None,
        description="Context about the file (max 50,000 characters; 100,000 combined across all files)",
    )
