import ipaddress
import os
import socket
import subprocess  # nosec B404  # Used for a bounded, isolated bare clone.
import sys
import time
from pathlib import Path

import psutil
from git import Repo
from pathspec import GitIgnoreSpec
from pydantic import BaseModel, Field, field_validator
from typing import Literal

from .ingestion import approved_url, relative_path, repository_blob, snapshot_digest
from .intelligence import language_of

IGNORED = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "target",
    ".next",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "vendor",
    "vendors",
    ".cache",
    "cache",
    "coverage",
    "generated",
}


class ImportFailure(ValueError):
    pass


def allowlist():
    return {
        entry.strip()
        for entry in os.getenv("REFYN_APPROVED_REPOS", "").split(",")
        if entry.strip()
    }


def budget(key, default):
    value = int(os.getenv(key, str(default)))
    if value <= 0:
        raise ValueError("Invalid operator limit")
    return value


class AnalysisScope(BaseModel):
    directories: list[str] = Field(default_factory=list, max_length=50)
    files: list[str] = Field(default_factory=list, max_length=300)
    languages: list[Literal["python", "javascript", "typescript", "java", "cpp"]] = (
        Field(default_factory=list)
    )

    @field_validator("directories", "files")
    @classmethod
    def validate_paths(cls, paths):
        return [relative_path(path) for path in paths]

    def includes(self, path, language):
        return (not self.languages or language in self.languages) and (
            not (self.directories or self.files)
            or path in self.files
            or any(path.startswith(directory + "/") for directory in self.directories)
        )


def repository_limits():
    return {
        "bytes": budget("MAX_REPO_BYTES", 50 * 1024 * 1024),
        "clone_bytes": budget("MAX_CLONE_BYTES", 50 * 1024 * 1024),
        "files": budget("MAX_FILES", 300),
        "lines": budget("MAX_LINES", 30_000),
        "ai_context_bytes": budget("REFYN_CONTEXT_BYTES", 48_000),
    }


def clone_disk_usage(directory):
    total = 0
    for base, _, names in os.walk(directory):
        for name in names:
            try:
                total += (Path(base) / name).stat().st_size
            except FileNotFoundError:
                # Git atomically renames pack and lock files while fetching.
                continue
    return total


def clone(url, folder, additional_approval=()):
    url = approved_url(url, allowlist().union(additional_approval))
    addresses = {
        row[4][0]
        for row in socket.getaddrinfo("github.com", 443, type=socket.SOCK_STREAM)
    }
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ImportFailure("unsafe_github_address")
    address = min(addresses, key=lambda a: (":" in a, a))
    if ":" in address:
        address = f"[{address}]"
    name = "git.exe" if os.name == "nt" else "git"
    candidates = (
        Path(entry) / name for entry in os.get_exec_path() if Path(entry).is_absolute()
    )
    git = next(
        (
            str(path)
            for path in candidates
            if path.is_file() and os.access(path, os.X_OK)
        ),
        None,
    )
    if not git:
        raise ImportFailure("git_unavailable")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "PATH",
            "PATHEXT",
            "TMP",
            "TEMP",
            "TMPDIR",
            "LANG",
        }
    }
    env.update(
        HOME=str(folder),
        USERPROFILE=str(folder),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="https",
        GIT_PYTHON_GIT_EXECUTABLE=git,
        GIT_TEMPLATE_DIR=str(folder / "template"),
    )
    (folder / "template").mkdir()
    settings = {
        "http.followRedirects": "false",
        "http.sslVerify": "true",
        "credential.helper": "",
        "credential.interactive": "false",
        "core.askPass": "",
        "http.proxy": "",
        "http.curloptResolve": f"github.com:443:{address}",
        "submodule.recurse": "false",
    }
    env["GIT_CONFIG_COUNT"] = str(len(settings))
    for i, (key, val) in enumerate(settings.items()):
        env[f"GIT_CONFIG_KEY_{i}"] = key
        env[f"GIT_CONFIG_VALUE_{i}"] = val
    dest = folder / "objects.git"
    limit = repository_limits()["clone_bytes"]
    deadline = time.monotonic() + 60
    with subprocess.Popen(  # nosec B603  # Fixed clone helper receives only an approved GitHub URL.
        [
            sys.executable,
            "-I",
            str(Path(__file__).with_name("_clone.py")),
            url,
            str(dest),
        ],
        cwd=folder,
        env=env,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise ImportFailure("clone_timeout")
                if dest.exists() and (actual := clone_disk_usage(dest)) > limit:
                    raise ImportFailure(
                        f"clone_size_limit ({actual} bytes, limit {limit})"
                    )
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                parent = psutil.Process(proc.pid)
                for child in reversed(parent.children(recursive=True)):
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass
                proc.kill()
        if proc.returncode:
            raise ImportFailure("anonymous_clone_failed")
        if (actual := clone_disk_usage(dest)) > limit:
            raise ImportFailure(f"clone_size_limit ({actual} bytes, limit {limit})")
    return dest


def read_tree(
    repo, max_bytes, max_files, max_lines, complete=None, *, scope=None, counts=None
):
    commit = repo.head.commit
    files = {}
    source = {} if complete is None else complete
    scope = scope or AnalysisScope()
    size = lines = entries = 0
    stack = [commit.tree]
    while stack:
        tree = stack.pop()
        for obj in tree:
            entries += 1
            if entries > 20000:
                raise ImportFailure("entry_limit")
            if obj.type == "tree":
                relative_path(obj.path)
                stack.append(obj)
                continue
            path = repository_blob(obj.path, format(obj.mode, "o"))
            size += obj.size
            if size > max_bytes:
                raise ImportFailure(
                    f"checkout_size_limit ({size} bytes, limit {max_bytes})"
                )
            source[path] = obj.data_stream.read(obj.size)

    ignores = {}
    for path, content in source.items():
        if path.split("/")[-1] == ".gitignore" and len(content) <= 65536:
            ignores[path.rpartition("/")[0]] = GitIgnoreSpec.from_lines(
                content.decode("utf8", errors="replace").splitlines()
            )
    eligible_files = eligible_lines = repository_text_lines = 0
    for path, data in source.items():
        if b"\0" in data:
            continue
        try:
            data.decode("utf8")
        except UnicodeDecodeError:
            continue
        count = len(data.splitlines())
        repository_text_lines += count
        parts = path.split("/")
        key = language_of(path)
        language = "typescript" if key == "tsx" else key
        if (
            not language
            or any(p.lower() in IGNORED for p in parts[:-1])
            or path.lower().endswith(
                (".min.js", ".min.jsx", ".map", ".generated.js", ".generated.ts")
            )
        ):
            continue
        ignored = False
        for depth in range(len(parts)):
            spec = ignores.get("/".join(parts[:depth]))
            if spec:
                match = spec.check_file("/".join(parts[depth:]))
                if match.include is not None:
                    ignored = match.include
        if ignored:
            continue
        eligible_files += 1
        eligible_lines += count
        if scope.includes(path, language):
            files[path] = data
            lines += count
    if counts is not None:
        counts.update(
            repository_bytes=size,
            repository_files=len(source),
            repository_text_lines=repository_text_lines,
            eligible_files=eligible_files,
            eligible_lines=eligible_lines,
            indexed_files=len(files),
            indexed_lines=lines,
        )
    if len(files) > max_files:
        raise ImportFailure(
            f"source_file_limit ({len(files)} files, limit {max_files})"
        )
    if lines > max_lines:
        raise ImportFailure(f"source_line_limit ({lines} lines, limit {max_lines})")
    if not files:
        raise ImportFailure("no_supported_sources")
    return commit.hexsha, snapshot_digest(files), files


def fetch_sources(
    url, folder, complete=None, additional_approval=(), *, scope=None, counts=None
):
    limits = repository_limits()
    with Repo(
        clone(url, folder, additional_approval)
        if additional_approval
        else clone(url, folder)
    ) as repo:
        repo.git.update_environment(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GIT_ALLOW_PROTOCOL="https",
        )
        return read_tree(
            repo,
            limits["bytes"],
            limits["files"],
            limits["lines"],
            complete,
            scope=scope,
            counts=counts,
        )
