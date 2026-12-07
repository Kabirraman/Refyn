"""Validate inputs before a repository is admitted to a Refyn workspace."""

import re
from hashlib import sha256
import ntpath
from pathlib import PureWindowsPath


def reserved_name(part: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)")


def github_url(url: str) -> str:
    match = REPOSITORY.fullmatch(url.removesuffix(".git"))
    if not match:
        raise ValueError("Expected a public GitHub HTTPS repository URL")
    owner, repo = match.groups()
    key = f"{owner}/{repo}".lower()
    if repo in {".", ".."} or len(owner) > 39 or len(repo) > 100:
        raise ValueError("Invalid GitHub repository name")
    return f"https://github.com/{key}.git"


def approved_url(url: str, approved: set[str]) -> str:
    canonical = github_url(url)
    if canonical.removeprefix("https://github.com/").removesuffix(".git") not in {
        item.lower() for item in approved
    }:
        raise ValueError("Repository is outside the operator allowlist")
    return canonical


def relative_path(name: str) -> str:
    if len(name) > 4096 or name.count("/") >= 64:
        raise ValueError("Repository path exceeds limits")
    for part in name.split("/"):
        if (
            not part
            or len(part.encode("utf-8")) > 255
            or part.endswith((".", " "))
            or part.lower() == ".git"
            or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
            or reserved_name(part)
        ):
            raise ValueError("Unsafe repository path")
    return name


def snapshot_digest(files: dict[str, bytes]) -> str:
    digest = sha256()
    entries = {}
    for name, content in sorted(files.items()):
        path = relative_path(name).encode("utf-8")
        parts = name.split("/")
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            entry = (prefix, depth == len(parts))
            if entries.setdefault(prefix.casefold(), entry) != entry:
                raise ValueError("File and directory paths collide")
        digest.update(len(path).to_bytes(8, "big"))
        digest.update(path)
        digest.update(sha256(content).digest())
    return digest.hexdigest()


def repository_blob(path: str, mode: str) -> str:
    """Admit regular Git blobs only, before any future filesystem materialization."""
    if mode not in {"100644", "100755"}:
        raise ValueError("Repository entry must be a regular file")
    path = relative_path(path)
    if any(part.casefold() == ".gitmodules" for part in path.split("/")):
        raise ValueError("Submodule configuration is unsupported")
    return path
