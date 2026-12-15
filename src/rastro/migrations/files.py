from __future__ import annotations

import os
import re
import stat
from collections.abc import Sequence
from fnmatch import fnmatchcase
from pathlib import Path

from rastro.migrations.models import FileStatus
from rastro.migrations.records import CollectedFile

__all__ = ["PathError", "collect_files", "matches_include", "parse_files_from"]

_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")
_UNREPRESENTABLE = re.compile(r"[\\\ud800-\udfff]")


class PathError(ValueError):
    def __init__(self) -> None:
        super().__init__("Ruta no válida: usa rutas relativas dentro del directorio actual.")


def parse_files_from(data: bytes) -> list[str]:
    return [part.decode("utf-8", errors="surrogateescape") for part in data.split(b"\0") if part]


def _canonical_path(path: str) -> str:
    if path.startswith(("/", "\\")) or _DRIVE_PREFIX.match(path):
        raise PathError()
    if ".." in path.replace("\\", "/").split("/"):
        raise PathError()
    if os.sep == "\\":
        path = path.replace("\\", "/")
    canonical = "/".join(segment for segment in path.split("/") if segment not in {"", "."})
    if not canonical or _DRIVE_PREFIX.match(canonical):
        raise PathError()
    return canonical


def _matches_pattern(segments: list[str], pattern: str) -> bool:
    positions = {0}
    for part in pattern.split("/"):
        if part == "**":
            # Desde la primera posición alcanzable, ** puede consumir cualquier número de segmentos.
            positions = set(range(min(positions), len(segments) + 1))
        else:
            literal_brackets = part.replace("[", "[[]")
            positions = {
                position + 1
                for position in positions
                if position < len(segments) and fnmatchcase(segments[position], literal_brackets)
            }
        if not positions:
            return False
    return len(segments) in positions


def matches_include(path: str, patterns: Sequence[str]) -> bool:
    segments = path.lower().split("/")
    return any(_matches_pattern(segments, pattern.lower()) for pattern in patterns)


def _open_no_follow(path: str, flags: int) -> int:
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    return os.open(path, flags)


def _read_file(file: Path, depth: int, max_bytes: int) -> tuple[FileStatus, str | None]:
    parents_below_root = file.parents[:depth - 1]
    try:
        for component in (*reversed(parents_below_root), file):
            info = os.lstat(component)
            is_reparse_point = (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            )
            if stat.S_ISLNK(info.st_mode) or is_reparse_point:
                return FileStatus.SKIPPED_SYMLINK, None
        if not stat.S_ISREG(info.st_mode):
            return FileStatus.UNREADABLE, None

        with open(file, "rb", buffering=0, opener=_open_no_follow) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return FileStatus.UNREADABLE, None
            data = bytearray()
            while len(data) <= max_bytes:
                chunk = handle.read(max_bytes + 1 - len(data))
                if not chunk:
                    break
                data.extend(chunk)
    except (OSError, ValueError):
        return FileStatus.UNREADABLE, None

    if len(data) > max_bytes:
        return FileStatus.SKIPPED_TOO_LARGE, None
    try:
        return FileStatus.ANALYZED, data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return FileStatus.SKIPPED_ENCODING, None


def collect_files(
    paths: Sequence[str],
    *,
    root: Path,
    include: Sequence[str],
    max_files: int = 500,
    max_bytes: int = 1_048_576,
) -> list[CollectedFile]:
    canonical = [_canonical_path(path) for path in paths]
    selected = sorted({path for path in canonical if matches_include(path, include)})

    files = []
    for index, path in enumerate(selected):
        display_path = _UNREPRESENTABLE.sub("\ufffd", path)
        text = None
        if index >= max_files:
            status = FileStatus.SKIPPED_LIMIT
        elif path != display_path:
            status = FileStatus.UNREADABLE
        else:
            status, text = _read_file(root / path, path.count("/") + 1, max_bytes)
        files.append(CollectedFile(display_path, status, text))
    return files
