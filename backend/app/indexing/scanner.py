"""Decides which files of a project may be read at all.

Skipped: what .gitignore excludes, dependency and build folders, hidden files, lockfiles, file types
that are not source or text, binaries, files over the size limit, and secret files. Credentials
inside the files that are kept are redacted (see `secrets.py`). A skipped file is only named in the
report; its content is never kept.
"""

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

import pathspec

from app.indexing.secrets import ENV_TEMPLATES, is_secret_file, must_skip, redact

MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 20_000

SKIPPED_DIRS = frozenset(
    {
        "node_modules",
        "vendor",
        "dist",
        "build",
        "out",
        "target",
        "coverage",
        ".next",
        ".nuxt",
        ".turbo",
        ".cache",
        "__pycache__",
        ".venv",
        "venv",
        ".git",
        "test-results",
        "playwright-report",
    }
)
LOCKFILES = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "go.sum",
        "uv.lock",
        "poetry.lock",
        "Cargo.lock",
        "composer.lock",
        "Gemfile.lock",
    }
)
LANGUAGES = {
    ".go": "go",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "tsx",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".py": "python",
    ".css": "css",
    ".scss": "scss",
    ".sql": "sql",
    ".md": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".html": "html",
    ".vue": "vue",
    ".svelte": "svelte",
    ".java": "java",
    ".kt": "kotlin",
    ".php": "php",
    ".rb": "ruby",
    ".cs": "csharp",
    ".rs": "rust",
    ".sh": "bash",
    ".toml": "toml",
    ".graphql": "graphql",
    ".prisma": "prisma",
}
# Plain-text files that are worth indexing; anything else (logs, data dumps, images) is not read.
TEXT_EXTENSIONS = {
    ".txt": "text",
    ".properties": "properties",
    ".ini": "ini",
    ".cfg": "ini",
    ".conf": "ini",
    ".xml": "xml",
    ".gradle": "text",
    ".tf": "text",
}
TEXT_NAMES = frozenset(
    {"Dockerfile", "Makefile", "Procfile", "go.mod", "go.work", "Gemfile", "Pipfile", "Jenkinsfile"}
)
BINARY_PROBE = 8192


@dataclass(frozen=True)
class ScannedFile:
    path: str  # relative, forward slashes
    absolute: Path
    language: str
    size: int
    sha256: str
    # Read once during the scan, with credentials already redacted; never re-read from disk.
    text: str = field(repr=False, default="")
    redactions: int = 0

    def read_text(self) -> str:
        return self.text


@dataclass(frozen=True)
class ScanReport:
    files: tuple[ScannedFile, ...]
    skipped: tuple[tuple[str, str], ...] = field(default=())  # (path, reason)
    truncated: bool = False

    @property
    def redactions(self) -> int:
        return sum(f.redactions for f in self.files)


def scan(
    root: Path, *, max_file_bytes: int = MAX_FILE_BYTES, max_files: int = MAX_FILES
) -> ScanReport:
    ignore = _GitIgnore(root)
    files: list[ScannedFile] = []
    skipped: list[tuple[str, str]] = []

    for directory, dirs, names in os.walk(root, followlinks=False):
        here = Path(directory)
        kept = []
        for name in sorted(dirs):
            relative_dir = _relative(here / name, root) + "/"
            if name.startswith("."):
                continue
            if ignore.matches(relative_dir):
                skipped.append((relative_dir, "gitignored"))
            elif name in SKIPPED_DIRS:
                skipped.append((relative_dir, "dependency or build folder"))
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(names):
            path = here / name
            relative = _relative(path, root)
            reason = _reason_to_skip(path, relative, name, ignore, max_file_bytes)
            if reason:
                skipped.append((relative, reason))
                continue
            data = _read_bounded(path, max_file_bytes)
            if data is None:
                skipped.append((relative, "too large"))
                continue
            if b"\x00" in data[:BINARY_PROBE]:
                skipped.append((relative, "binary"))
                continue
            language = language_of(name)
            text = data.decode("utf-8", errors="replace")
            if must_skip(text):
                skipped.append((relative, "secret"))
                continue
            clean, redactions = redact(text, language)
            files.append(
                ScannedFile(
                    path=relative,
                    absolute=path,
                    language=language,
                    size=len(data),
                    sha256=hashlib.sha256(clean.encode()).hexdigest(),
                    text=clean,
                    redactions=redactions,
                )
            )
            if len(files) >= max_files:
                return ScanReport(tuple(files), tuple(skipped), truncated=True)
    return ScanReport(tuple(files), tuple(skipped))


def language_of(name: str) -> str:
    """The parser language, or "" for a file type that is not indexed."""
    if name in TEXT_NAMES:
        return "text"
    if name in ENV_TEMPLATES:
        return "dotenv"
    suffix = Path(name).suffix.lower()
    return LANGUAGES.get(suffix) or TEXT_EXTENSIONS.get(suffix, "")


def _read_bounded(path: Path, max_bytes: int) -> bytes | None:
    """At most max_bytes; None when the file is larger (it may have grown since the stat)."""
    with path.open("rb") as handle:
        data = handle.read(max_bytes + 1)
    return None if len(data) > max_bytes else data


def _reason_to_skip(
    path: Path, relative: str, name: str, ignore: "_GitIgnore", max_bytes: int
) -> str | None:
    if path.is_symlink() or not path.is_file():
        return "not a regular file"
    if is_secret_file(name):
        return "secret"
    if name.startswith(".") and name not in ENV_TEMPLATES:
        return "hidden"
    if ignore.matches(relative):
        return "gitignored"
    if name in LOCKFILES or name.endswith((".min.js", ".min.css", ".map")):
        return "generated"
    if not language_of(name):
        return "not a source or text file"
    if path.stat().st_size > max_bytes:
        return "too large"
    return None


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


class _GitIgnore:
    """The root .gitignore plus nested ones, each applied to its own folder."""

    def __init__(self, root: Path) -> None:
        self._specs: list[tuple[str, pathspec.GitIgnoreSpec]] = []
        for directory, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS and not d.startswith(".")]
            if ".gitignore" in names:
                prefix = _relative(Path(directory), root)
                lines = (Path(directory) / ".gitignore").read_text(errors="replace").splitlines()
                self._specs.append(
                    (
                        "" if prefix == "." else prefix + "/",
                        pathspec.GitIgnoreSpec.from_lines(lines),
                    )
                )

    def matches(self, relative: str) -> bool:
        return any(
            relative.startswith(prefix) and spec.match_file(relative[len(prefix) :])
            for prefix, spec in self._specs
        )
