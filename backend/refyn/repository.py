import ipaddress
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import psutil
from git import Repo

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
    git = shutil.which("git")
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
    limit = budget("MAX_REPO_BYTES", 10 * 1024 * 1024)
    deadline = time.monotonic() + 60
    with subprocess.Popen(
        [
            sys.executable,
            "-I",
            str(Path(__file__).with_name("_clone.py")),
            url,
            str(dest),
        ],
        cwd=folder,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise ImportFailure("clone_timeout")
                if dest.exists() and clone_disk_usage(dest) > limit + 1024 * 1024:
                    raise ImportFailure("clone_size_limit")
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
    return dest


def read_tree(repo, max_bytes, max_files, max_lines, complete=None):
    commit = repo.head.commit
    files = {}
    size = lines = count = entries = 0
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
                raise ImportFailure("checkout_size_limit")
            data = obj.data_stream.read(obj.size) if complete is not None else None
            if complete is not None:
                complete[path] = data
            parts = path.split("/")
            if any(p.lower() in IGNORED for p in parts) or not language_of(path):
                continue
            count += 1
            if count > max_files:
                raise ImportFailure("source_file_limit")
            if data is None:
                data = obj.data_stream.read(obj.size)
            if b"\0" in data:
                raise ImportFailure("binary_source")
            try:
                data.decode("utf8")
            except UnicodeDecodeError as exc:
                raise ImportFailure("unsupported_source_encoding") from exc
            lines += len(data.splitlines())
            if lines > max_lines:
                raise ImportFailure("source_line_limit")
            files[path] = data
    if not files:
        raise ImportFailure("no_supported_sources")
    return commit.hexsha, snapshot_digest(files), files


def fetch_sources(url, folder, complete=None, additional_approval=()):
    with Repo(
        clone(url, folder, additional_approval)
        if additional_approval
        else clone(url, folder)
    ) as repo:
        return read_tree(
            repo,
            budget("MAX_REPO_BYTES", 10 * 1024 * 1024),
            budget("MAX_FILES", 30),
            budget("MAX_LINES", 3000),
            complete,
        )
