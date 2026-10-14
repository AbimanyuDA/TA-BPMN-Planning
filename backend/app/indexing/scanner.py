"""Decides which files of a project may be read at all.

Skipped: what .gitignore excludes, dependency and build folders, hidden files, lockfiles, binaries,
files over the size limit, and anything that looks like a secret. A skipped file is only named in
the report, never read into memory past the check.
"""

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import pathspec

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
ENV_TEMPLATES = frozenset({".env.example", ".env.sample", ".env.template"})
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".crt", ".der")
SECRET_NAMES = frozenset(
    {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".npmrc", ".netrc", ".pypirc"}
)
SECRET_CONTENT = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    rb"|\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{16,}"
    rb"|\bsk-[A-Za-z0-9-]{20,}"
    rb"|\bAKIA[0-9A-Z]{16}\b"
    rb"|\bgh[pousr]_[A-Za-z0-9]{36}\b"
    rb"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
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
TEXT_NAMES = frozenset({"Dockerfile", "Makefile", "Procfile"})


@dataclass(frozen=True)
class ScannedFile:
    path: str  # relative, forward slashes
    absolute: Path
    language: str
    size: int
    sha256: str

    def read_text(self) -> str:
        return self.absolute.read_bytes().decode("utf-8", errors="replace")


@dataclass(frozen=True)
class ScanReport:
    files: tuple[ScannedFile, ...]
    skipped: tuple[tuple[str, str], ...] = field(default=())  # (path, reason)
    truncated: bool = False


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
            data = path.read_bytes()
            content_reason = _content_reason(data)
            if content_reason:
                skipped.append((relative, content_reason))
                continue
            files.append(
                ScannedFile(
                    path=relative,
                    absolute=path,
                    language=language_of(name),
                    size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                )
            )
            if len(files) >= max_files:
                return ScanReport(tuple(files), tuple(skipped), truncated=True)
    return ScanReport(tuple(files), tuple(skipped))


def language_of(name: str) -> str:
    if name in TEXT_NAMES:
        return "text"
    return LANGUAGES.get(Path(name).suffix.lower(), "text")


def _reason_to_skip(
    path: Path, relative: str, name: str, ignore: "_GitIgnore", max_bytes: int
) -> str | None:
    if path.is_symlink() or not path.is_file():
        return "not a regular file"
    if name.startswith(".env") and name not in ENV_TEMPLATES:
        return "secret"
    if name in SECRET_NAMES or name.lower().endswith(SECRET_SUFFIXES):
        return "secret"
    if name.startswith(".") and name not in ENV_TEMPLATES:
        return "hidden"
    if ignore.matches(relative):
        return "gitignored"
    if name in LOCKFILES or name.endswith((".min.js", ".min.css", ".map")):
        return "generated"
    if path.stat().st_size > max_bytes:
        return "too large"
    return None


def _content_reason(data: bytes) -> str | None:
    if b"\x00" in data[:8192]:
        return "binary"
    if SECRET_CONTENT.search(data):
        return "secret"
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
