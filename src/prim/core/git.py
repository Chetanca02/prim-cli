"""Git wrapper for prim.

Provides a unified interface for running Git commands with consistent error handling,
logging, and path normalization across platforms.

Per spec 003 §9:
- Runs git via subprocess.run with check=False, captures stdout/stderr
- Non-zero exit: returns structured error with command, exit code, and stderr
- -v logs the command and timing to stderr
- All paths passed to Git are absolute and use forward slashes on every OS
- Does not change GIT_DIR or GIT_WORK_TREE; relies on working directory being workspace root
"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class GitResult:
    """Result of a Git command execution."""
    exit_code: int
    stdout: str
    stderr: str
    command: list[str]
    duration_ms: float

    @property
    def success(self) -> bool:
        return self.exit_code == 0


@dataclass
class GitError(Exception):
    """Structured Git error with diagnostic information."""
    code: str  # E201, E210, E220, W221, E230, E231
    message: str
    command: list[str] | None = None
    exit_code: int | None = None
    stderr: str | None = None

    def __str__(self) -> str:
        parts = [f"error: {self.code}: {self.message}"]
        if self.command:
            parts.append(f"  command: {' '.join(self.command)}")
        if self.exit_code is not None:
            parts.append(f"  exit code: {self.exit_code}")
        if self.stderr:
            parts.append(f"  stderr: {self.stderr.strip()}")
        return "\n".join(parts)


class GitWrapper:
    """Wrapper for Git commands with consistent error handling and logging."""

    # Error codes per spec 003 §9.1
    ERROR_CODES = {
        "E201": "Tag or ref not found",
        "E210": "Uncommitted changes block restore",
        "E220": "No primitives given to commit",
        "W221": "Primitive given to commit has no changes",
        "E230": "Git not on PATH",
        "E231": "Git command failed",
    }

    def __init__(self, workspace_root: Path | str, verbose: bool = False):
        """Initialize the Git wrapper.

        Args:
            workspace_root: The workspace root directory (should be Git repo root)
            verbose: If True, log commands and timing to stderr
        """
        self.workspace_root = Path(workspace_root).resolve()
        self.verbose = verbose

    def _normalize_path(self, path: Path | str) -> str:
        """Convert a path to absolute with forward slashes for Git."""
        p = Path(path).resolve()
        # Make it relative to workspace root if possible, else absolute
        try:
            rel = p.relative_to(self.workspace_root)
            return rel.as_posix()
        except ValueError:
            # Path is outside workspace - use absolute with forward slashes
            return p.as_posix()

    def _log(self, message: str) -> None:
        """Log a message to stderr if verbose mode is enabled."""
        if self.verbose:
            print(message, file=os.sys.stderr)

    def run(self, *args: str, cwd: Path | str | None = None, **kwargs: Any) -> GitResult:
        """Run a Git command and return the result.

        Args:
            *args: Git subcommand and arguments (e.g., "status", "--porcelain")
            cwd: Working directory (defaults to workspace_root)
            **kwargs: Additional arguments passed to subprocess.run

        Returns:
            GitResult with exit_code, stdout, stderr, command, and duration_ms

        Raises:
            GitError: If git is not found (E230) or command fails with structured error
        """
        command = ["git", *args]
        working_dir = Path(cwd or self.workspace_root).resolve()

        self._log(f"[git] {' '.join(command)} (cwd={working_dir})")

        start = time.perf_counter()
        try:
            result = subprocess.run(
                command,
                cwd=working_dir,
                capture_output=True,
                text=True,
                check=False,
                **kwargs,
            )
        except FileNotFoundError:
            duration_ms = (time.perf_counter() - start) * 1000
            raise GitError(
                code="E230",
                message=self.ERROR_CODES["E230"],
                command=command,
                exit_code=-1,
                stderr="git not found on PATH",
            ) from None

        duration_ms = (time.perf_counter() - start) * 1000
        self._log(f"[git] exit={result.returncode} duration={duration_ms:.1f}ms")

        git_result = GitResult(
            exit_code=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
            command=command,
            duration_ms=duration_ms,
        )

        return git_result

    def run_or_raise(self, *args: str, **kwargs: Any) -> GitResult:
        """Run a Git command and raise GitError on non-zero exit."""
        result = self.run(*args, **kwargs)
        if not result.success:
            raise GitError(
                code="E231",
                message=self.ERROR_CODES["E231"],
                command=result.command,
                exit_code=result.exit_code,
                stderr=result.stderr,
            )
        return result

    # --- Convenience methods for spec 003 commands ---

    def status_porcelain(self, path: Path | str | None = None) -> GitResult:
        """Run `git status --porcelain` on a path."""
        args = ["status", "--porcelain"]
        if path:
            args.append(self._normalize_path(path))
        return self.run(*args)

    def diff_name_only(self, from_ref: str, to_ref: str, path: Path | str) -> GitResult:
        """Run `git diff --name-only <from>:<path> <to>:<path>`."""
        norm_path = self._normalize_path(path)
        args = ["diff", "--name-only", f"{from_ref}:{norm_path}", f"{to_ref}:{norm_path}"]
        return self.run(*args)

    def diff_full(self, from_ref: str, to_ref: str, path: Path | str) -> GitResult:
        """Run `git diff <from>:<path> <to>:<path>`."""
        norm_path = self._normalize_path(path)
        args = ["diff", f"{from_ref}:{norm_path}", f"{to_ref}:{norm_path}"]
        return self.run(*args)

    def diff_stat(self, from_ref: str, to_ref: str, path: Path | str) -> GitResult:
        """Run `git diff --stat <from>:<path> <to>:<path>`."""
        norm_path = self._normalize_path(path)
        args = ["diff", "--stat", f"{from_ref}:{norm_path}", f"{to_ref}:{norm_path}"]
        return self.run(*args)

    def log_oneline(self, path: Path | str, limit: int = 10) -> GitResult:
        """Run `git log --oneline -n <limit> -- <path>`."""
        norm_path = self._normalize_path(path)
        args = ["log", "--oneline", f"-n{limit}", "--", norm_path]
        return self.run(*args)

    def log_full(self, path: Path | str, limit: int = 10) -> GitResult:
        """Run `git log --format=full -n <limit> -- <path>`."""
        norm_path = self._normalize_path(path)
        # Full format: hash, author, date, subject, body
        fmt = "%H%00%an%00%ad%00%s%00%b"
        args = ["log", f"--format={fmt}", f"-n{limit}", "--", norm_path]
        return self.run(*args)

    def for_each_ref_tags(self, pattern: str) -> GitResult:
        """Run `git for-each-ref --format='%(refname:short) %(creatordate:short)' <pattern>`."""
        fmt = "%(refname:short)%00%(creatordate:short)%00%(taggername)%00%(taggeremail)%00%(taggerdate:short)%00%(contents)"
        args = ["for-each-ref", f"--format={fmt}", pattern]
        return self.run(*args)

    def tag_exists(self, tag_name: str) -> bool:
        """Check if a tag exists locally."""
        result = self.run("rev-parse", "-q", "--verify", f"refs/tags/{tag_name}")
        return result.success

    def get_tag_info(self, tag_name: str) -> GitResult:
        """Get tag information (annotated tag message, tagger date, etc.)."""
        # Check if annotated tag
        result = self.run("tag", "-l", "--format=%(taggername) %(taggeremail) %(taggerdate:short) %(contents)", tag_name)
        return result

    def checkout_files(self, tag: str, path: Path | str) -> GitResult:
        """Run `git checkout <tag> -- <path>`."""
        norm_path = self._normalize_path(path)
        args = ["checkout", tag, "--", norm_path]
        return self.run(*args)

    def add_files(self, *paths: Path | str) -> GitResult:
        """Run `git add -- <paths...>`."""
        norm_paths = [self._normalize_path(p) for p in paths]
        args = ["add", "--", *norm_paths]
        return self.run(*args)

    def commit(self, message: str) -> GitResult:
        """Run `git commit -m <message>`."""
        args = ["commit", "-m", message]
        return self.run(*args)

    def create_annotated_tag(self, tag_name: str, message: str, sign: bool = False) -> GitResult:
        """Create an annotated tag."""
        args = ["tag", "-a", tag_name, "-m", message]
        if sign:
            args.insert(2, "-s")  # git tag -a -s
        return self.run(*args)

    def push(self, remote: str = "origin", *refs: str) -> GitResult:
        """Run `git push <remote> <refs...>`."""
        args = ["push", remote, *refs]
        return self.run(*args)

    def rev_parse(self, ref: str) -> GitResult:
        """Run `git rev-parse <ref>`."""
        args = ["rev-parse", ref]
        return self.run(*args)

    def is_inside_repo(self) -> bool:
        """Check if workspace root is inside a Git repository."""
        result = self.run("rev-parse", "--is-inside-work-tree")
        return result.success and result.stdout.strip() == "true"

    def get_repo_root(self) -> GitResult:
        """Run `git rev-parse --show-toplevel`."""
        return self.run("rev-parse", "--show-toplevel")

    def get_initial_commit(self, path: Path | str) -> GitResult:
        """Get the initial commit that touched a path."""
        norm_path = self._normalize_path(path)
        args = ["log", "--diff-filter=A", "--format=%H", "--reverse", "--", norm_path]
        return self.run(*args)

    def describe_tags(self, pattern: str) -> GitResult:
        """Run `git describe --tags --match <pattern>` to find latest tag."""
        args = ["describe", "--tags", "--match", pattern, "--always"]
        return self.run(*args)


def create_git_wrapper(workspace_root: Path | str, verbose: bool = False) -> GitWrapper:
    """Factory function to create a GitWrapper instance."""
    return GitWrapper(workspace_root, verbose)
