"""Safe read-only filesystem tools restricted to explicit allowed roots."""

from __future__ import annotations

import codecs
import os
import stat
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import NoReturn, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.persistence import EventStore

from .contracts import (
    ToolContext,
    ToolContract,
    ToolErrorCode,
    ToolExecutionError,
    ToolHandler,
    ToolLimits,
    ToolPermission,
    ToolRisk,
)
from .registry import ToolRegistry

MAX_PATH_LENGTH = 4_096
DEFAULT_READ_BYTES = 16_384
MAX_READ_BYTES = 65_536
MAX_READ_OFFSET = 100_000_000


class FilesystemPolicyError(ValueError):
    """The filesystem tool policy has no usable allowed roots."""


class EntryKind(StrEnum):
    FILE = "file"
    DIRECTORY = "directory"
    SYMLINK = "symlink"
    OTHER = "other"


class FileKind(StrEnum):
    FILE = "file"
    DIRECTORY = "directory"
    OTHER = "other"


def _validate_path_text(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("path must be a non-empty string")
    if "\x00" in value:
        raise ValueError("path must not contain NUL bytes")
    if len(value) > MAX_PATH_LENGTH:
        raise ValueError(f"path exceeds {MAX_PATH_LENGTH} characters")
    return value


class ListDirectoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(default=".", min_length=1, max_length=MAX_PATH_LENGTH)
    max_entries: int = Field(default=100, ge=1, le=1_000)

    @field_validator("path")
    @classmethod
    def _valid_path(cls, value: str) -> str:
        return _validate_path_text(value)


class DirectoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    kind: EntryKind
    size_bytes: int | None = Field(default=None, ge=0)


class ListDirectoryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    entries: list[DirectoryEntry]
    truncated: bool = False


class FileMetadataArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=MAX_PATH_LENGTH)

    @field_validator("path")
    @classmethod
    def _valid_path(cls, value: str) -> str:
        return _validate_path_text(value)


class FileMetadataResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    name: str
    kind: FileKind
    size_bytes: int = Field(ge=0)
    modified_at: datetime


class ReadTextFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=MAX_PATH_LENGTH)
    offset_bytes: int = Field(default=0, ge=0, le=MAX_READ_OFFSET)
    max_bytes: int = Field(default=DEFAULT_READ_BYTES, ge=1, le=MAX_READ_BYTES)

    @field_validator("path")
    @classmethod
    def _valid_path(cls, value: str) -> str:
        return _validate_path_text(value)


class ReadTextFileResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    content: str
    encoding: str = "utf-8"
    offset_bytes: int = Field(ge=0)
    bytes_read: int = Field(ge=0)
    next_offset_bytes: int = Field(ge=0)
    total_size_bytes: int = Field(ge=0)
    truncated: bool = False


class FilesystemPolicy:
    """Explicit-root path boundary with traversal and symlink escape checks."""

    def __init__(self, allowed_roots: Sequence[Path | str]) -> None:
        if isinstance(allowed_roots, (str, bytes, Path)):
            raise FilesystemPolicyError("allowed_roots must be a sequence of directory paths")
        raw_roots = list(allowed_roots)
        if not raw_roots:
            raise FilesystemPolicyError("at least one allowed root is required")

        resolved_roots: list[Path] = []
        for raw_root in raw_roots:
            if not isinstance(raw_root, (str, Path)) or not str(raw_root):
                raise FilesystemPolicyError("allowed roots must be non-empty paths")
            try:
                resolved = Path(raw_root).expanduser().resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                raise FilesystemPolicyError(f"allowed root is not accessible: {raw_root}") from exc
            if not resolved.is_dir():
                raise FilesystemPolicyError(f"allowed root is not a directory: {raw_root}")
            if resolved not in resolved_roots:
                resolved_roots.append(resolved)

        self._roots = tuple(resolved_roots)
        self.primary_root = self._roots[0]

    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        return self._roots

    def resolve(self, raw_path: str) -> Path:
        """Resolve a tool path inside the allowed roots or raise a typed error."""

        if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
            raise ToolExecutionError(
                ToolErrorCode.INVALID_PATH,
                "path must be a non-empty string without NUL bytes",
            )
        if len(raw_path) > MAX_PATH_LENGTH:
            raise ToolExecutionError(
                ToolErrorCode.INVALID_PATH,
                f"path exceeds {MAX_PATH_LENGTH} characters",
            )

        candidate = Path(raw_path)
        if not candidate.is_absolute() and candidate.drive:
            raise ToolExecutionError(
                ToolErrorCode.INVALID_PATH, "drive-relative paths are not allowed"
            )
        is_absolute = candidate.is_absolute()
        lexically_joined = candidate if is_absolute else self.primary_root / candidate
        lexical_path = Path(os.path.abspath(str(lexically_joined)))

        if not any(_is_within(lexical_path, root) for root in self._roots):
            if is_absolute:
                raise ToolExecutionError(
                    ToolErrorCode.PATH_NOT_ALLOWED,
                    "path is outside the allowed roots",
                )
            raise ToolExecutionError(
                ToolErrorCode.PATH_TRAVERSAL,
                "relative path escapes the allowed root",
            )

        try:
            resolved = lexical_path.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise ToolExecutionError(
                ToolErrorCode.INVALID_PATH,
                "path could not be resolved safely",
            ) from exc

        if not any(_is_within(resolved, root) for root in self._roots):
            raise ToolExecutionError(
                ToolErrorCode.SYMLINK_ESCAPE,
                "path resolves outside the allowed roots",
            )
        return resolved


def _is_within(path: Path, root: Path) -> bool:
    try:
        normalized_path = os.path.normcase(os.path.abspath(str(path)))
        normalized_root = os.path.normcase(os.path.abspath(str(root)))
        return os.path.commonpath([normalized_path, normalized_root]) == normalized_root
    except ValueError:
        return False


def _raise_os_error(exc: OSError, path: Path) -> NoReturn:
    label = path.name or str(path)
    if isinstance(exc, FileNotFoundError):
        raise ToolExecutionError(
            ToolErrorCode.NOT_FOUND,
            f"path does not exist: {label}",
        ) from exc
    if isinstance(exc, PermissionError):
        raise ToolExecutionError(
            ToolErrorCode.PERMISSION_DENIED,
            f"permission denied: {label}",
        ) from exc
    if isinstance(exc, NotADirectoryError):
        raise ToolExecutionError(
            ToolErrorCode.NOT_A_DIRECTORY,
            f"not a directory: {label}",
        ) from exc
    if isinstance(exc, IsADirectoryError):
        raise ToolExecutionError(
            ToolErrorCode.NOT_A_FILE,
            f"not a regular file: {label}",
        ) from exc
    raise ToolExecutionError(
        ToolErrorCode.IO_ERROR,
        f"filesystem operation failed: {label}",
    ) from exc


class ListDirectoryHandler:
    def __init__(self, policy: FilesystemPolicy) -> None:
        self.policy = policy

    def __call__(self, arguments: BaseModel, context: ToolContext) -> ListDirectoryResult:
        args = cast(ListDirectoryArgs, arguments)
        context.check_deadline()
        resolved = self.policy.resolve(args.path)
        if not resolved.exists():
            raise ToolExecutionError(
                ToolErrorCode.NOT_FOUND,
                f"directory does not exist: {resolved.name or resolved}",
            )
        if not resolved.is_dir():
            raise ToolExecutionError(
                ToolErrorCode.NOT_A_DIRECTORY,
                f"path is not a directory: {resolved.name or resolved}",
            )

        entries: list[DirectoryEntry] = []
        truncated = False
        try:
            with os.scandir(resolved) as iterator:
                for entry in iterator:
                    context.check_deadline()
                    if len(entries) >= args.max_entries:
                        truncated = True
                        break
                    entries.append(_entry_from_direntry(entry))
        except ToolExecutionError:
            raise
        except OSError as exc:
            _raise_os_error(exc, resolved)

        entries.sort(key=lambda entry: entry.name)
        return ListDirectoryResult(path=str(resolved), entries=entries, truncated=truncated)


def _entry_from_direntry(entry: os.DirEntry[str]) -> DirectoryEntry:
    try:
        if entry.is_symlink():
            return DirectoryEntry(name=entry.name, kind=EntryKind.SYMLINK)
        if entry.is_dir(follow_symlinks=False):
            return DirectoryEntry(name=entry.name, kind=EntryKind.DIRECTORY)
        if entry.is_file(follow_symlinks=False):
            size_bytes = entry.stat(follow_symlinks=False).st_size
            return DirectoryEntry(
                name=entry.name,
                kind=EntryKind.FILE,
                size_bytes=max(0, size_bytes),
            )
    except OSError:
        pass
    return DirectoryEntry(name=entry.name, kind=EntryKind.OTHER)


class FileMetadataHandler:
    def __init__(self, policy: FilesystemPolicy) -> None:
        self.policy = policy

    def __call__(self, arguments: BaseModel, context: ToolContext) -> FileMetadataResult:
        args = cast(FileMetadataArgs, arguments)
        context.check_deadline()
        resolved = self.policy.resolve(args.path)
        try:
            stat_result = resolved.stat()
        except OSError as exc:
            _raise_os_error(exc, resolved)

        mode = stat_result.st_mode
        if stat.S_ISREG(mode):
            kind = FileKind.FILE
        elif stat.S_ISDIR(mode):
            kind = FileKind.DIRECTORY
        else:
            kind = FileKind.OTHER
        return FileMetadataResult(
            path=str(resolved),
            name=resolved.name,
            kind=kind,
            size_bytes=max(0, stat_result.st_size),
            modified_at=datetime.fromtimestamp(stat_result.st_mtime, tz=UTC),
        )


class ReadTextFileHandler:
    def __init__(self, policy: FilesystemPolicy) -> None:
        self.policy = policy

    def __call__(self, arguments: BaseModel, context: ToolContext) -> ReadTextFileResult:
        args = cast(ReadTextFileArgs, arguments)
        context.check_deadline()
        resolved = self.policy.resolve(args.path)
        try:
            path_stat = resolved.stat()
        except OSError as exc:
            _raise_os_error(exc, resolved)
        if not stat.S_ISREG(path_stat.st_mode):
            raise ToolExecutionError(
                ToolErrorCode.NOT_A_FILE,
                f"path is not a regular file: {resolved.name or resolved}",
            )

        try:
            with resolved.open("rb") as stream:
                stat_result = os.fstat(stream.fileno())
                if not stat.S_ISREG(stat_result.st_mode):
                    raise ToolExecutionError(
                        ToolErrorCode.NOT_A_FILE,
                        "path is not a regular file",
                    )
                total_size = max(0, stat_result.st_size)
                stream.seek(args.offset_bytes)
                context.check_deadline()
                raw = stream.read(args.max_bytes + 1)
        except ToolExecutionError:
            raise
        except OSError as exc:
            _raise_os_error(exc, resolved)

        truncated = len(raw) > args.max_bytes
        if truncated:
            raw = raw[: args.max_bytes]
        context.check_deadline()

        decoder = codecs.getincrementaldecoder("utf-8")("strict")
        try:
            content = decoder.decode(raw, final=not truncated)
        except UnicodeDecodeError as exc:
            raise ToolExecutionError(
                ToolErrorCode.INVALID_ENCODING,
                "file is not valid UTF-8 text",
            ) from exc
        pending, _ = decoder.getstate()
        bytes_read = len(raw) - len(pending)
        return ReadTextFileResult(
            path=str(resolved),
            content=content,
            offset_bytes=args.offset_bytes,
            bytes_read=bytes_read,
            next_offset_bytes=args.offset_bytes + bytes_read,
            total_size_bytes=total_size,
            truncated=truncated,
        )


def _read_errors() -> frozenset[ToolErrorCode]:
    return frozenset(
        {
            ToolErrorCode.PATH_NOT_ALLOWED,
            ToolErrorCode.PATH_TRAVERSAL,
            ToolErrorCode.SYMLINK_ESCAPE,
            ToolErrorCode.INVALID_PATH,
            ToolErrorCode.NOT_FOUND,
            ToolErrorCode.NOT_A_FILE,
            ToolErrorCode.NOT_A_DIRECTORY,
            ToolErrorCode.PERMISSION_DENIED,
            ToolErrorCode.INVALID_ENCODING,
            ToolErrorCode.IO_ERROR,
        }
    )


def _directory_errors() -> frozenset[ToolErrorCode]:
    return frozenset(
        {
            ToolErrorCode.PATH_NOT_ALLOWED,
            ToolErrorCode.PATH_TRAVERSAL,
            ToolErrorCode.SYMLINK_ESCAPE,
            ToolErrorCode.INVALID_PATH,
            ToolErrorCode.NOT_FOUND,
            ToolErrorCode.NOT_A_DIRECTORY,
            ToolErrorCode.PERMISSION_DENIED,
            ToolErrorCode.IO_ERROR,
        }
    )


def filesystem_tool_bindings(
    policy: FilesystemPolicy,
) -> tuple[tuple[ToolContract, ToolHandler], ...]:
    """Build the built-in read-only filesystem tool contracts and handlers."""

    read_permissions = frozenset({ToolPermission.FILESYSTEM_READ})
    return (
        (
            ToolContract(
                name="filesystem.list_directory",
                version="1.0.0",
                description=(
                    "List direct entries in a directory inside an allowed root, with "
                    "bounded entry count."
                ),
                args_model=ListDirectoryArgs,
                result_model=ListDirectoryResult,
                error_codes=_directory_errors(),
                limits=ToolLimits(timeout_ms=3_000, max_output_bytes=65_536),
                permissions=read_permissions,
                risk=ToolRisk.READ_ONLY,
            ),
            ListDirectoryHandler(policy),
        ),
        (
            ToolContract(
                name="filesystem.file_metadata",
                version="1.0.0",
                description=(
                    "Read bounded metadata for one file or directory inside an allowed root."
                ),
                args_model=FileMetadataArgs,
                result_model=FileMetadataResult,
                error_codes=frozenset(
                    {
                        ToolErrorCode.PATH_NOT_ALLOWED,
                        ToolErrorCode.PATH_TRAVERSAL,
                        ToolErrorCode.SYMLINK_ESCAPE,
                        ToolErrorCode.INVALID_PATH,
                        ToolErrorCode.NOT_FOUND,
                        ToolErrorCode.NOT_A_DIRECTORY,
                        ToolErrorCode.PERMISSION_DENIED,
                        ToolErrorCode.IO_ERROR,
                    }
                ),
                limits=ToolLimits(timeout_ms=1_000, max_output_bytes=8_192),
                permissions=read_permissions,
                risk=ToolRisk.READ_ONLY,
            ),
            FileMetadataHandler(policy),
        ),
        (
            ToolContract(
                name="filesystem.read_text_file",
                version="1.0.0",
                description=(
                    "Read a bounded UTF-8 byte range from a regular file inside an allowed root."
                ),
                args_model=ReadTextFileArgs,
                result_model=ReadTextFileResult,
                error_codes=_read_errors(),
                limits=ToolLimits(timeout_ms=3_000, max_output_bytes=131_072),
                permissions=read_permissions,
                risk=ToolRisk.READ_ONLY,
            ),
            ReadTextFileHandler(policy),
        ),
    )


def register_filesystem_tools(registry: ToolRegistry, policy: FilesystemPolicy) -> None:
    for contract, handler in filesystem_tool_bindings(policy):
        registry.register(contract, handler)


def build_readonly_registry(
    events: EventStore,
    allowed_roots: Sequence[Path | str],
) -> ToolRegistry:
    """Create a registry with the built-in safe filesystem tools registered."""

    policy = FilesystemPolicy(allowed_roots)
    registry = ToolRegistry(events)
    register_filesystem_tools(registry, policy)
    return registry


__all__ = [
    "DEFAULT_READ_BYTES",
    "MAX_READ_BYTES",
    "DirectoryEntry",
    "EntryKind",
    "FileKind",
    "FileMetadataArgs",
    "FileMetadataHandler",
    "FileMetadataResult",
    "FilesystemPolicy",
    "FilesystemPolicyError",
    "ListDirectoryArgs",
    "ListDirectoryHandler",
    "ListDirectoryResult",
    "MAX_PATH_LENGTH",
    "MAX_READ_OFFSET",
    "ReadTextFileArgs",
    "ReadTextFileHandler",
    "ReadTextFileResult",
    "build_readonly_registry",
    "filesystem_tool_bindings",
    "register_filesystem_tools",
]
