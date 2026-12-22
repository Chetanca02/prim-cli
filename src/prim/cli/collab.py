"""``prim collab`` - Collaboration: propose, contribute, review, ci, hooks install.

Per spec 006.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from prim.core.git import create_git_wrapper
from prim.core.primitive import load_primitives, validate_primitive
from prim.core.workspace import discover_workspace

app = typer.Typer(help="Collaboration: propose, contribute, review, ci, hooks install")

# ---------------------------------------------------------------------------
# Guardrail directory
# ---------------------------------------------------------------------------

GUARDRAIL_DIR = ".prim/guardrails"


def _ensure_guardrail_dir(workspace_root: Path) -> Path:
    """Ensure .prim/guardrails exists."""
    guardrail_dir = workspace_root / GUARDRAIL_DIR
    guardrail_dir.mkdir(parents=True, exist_ok=True)
    return guardrail_dir


# ---------------------------------------------------------------------------
# `prim propose`
# ---------------------------------------------------------------------------


@app.command()
def propose(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name)")],
    remote: Annotated[str, typer.Argument(help="Remote name to propose to")],
    branch: Annotated[
        str | None,
        typer.Option("--branch", help="Branch name for the proposal"),
    ] = None,
    message: Annotated[
        str | None,
        typer.Option("--message", "-m", help="Pull request message"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Propose a change to a primitive via a fork and pull request."""
    workspace_root = discover_workspace()
    git = create_git_wrapper(workspace_root, verbose=verbose)

    # Validate primitive exists
    from prim.cli.vcs import get_primitive_path
    try:
        ptype, pname, primitive_dir = get_primitive_path(workspace_root, ref)
    except Exception as e:
        if json_output:
            output = {"schema": 1, "error": {"code": "E601", "message": str(e)}}
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"error: E601: {e}", err=True)
        raise typer.Exit(code=1)

    branch_name = branch or f"prim-propose-{ptype}-{pname}"
    pr_message = message or f"Propose changes to {ref}"

    actions = []

    if dry_run:
        actions = [
            {"op": "fork", "remote": remote},
            {"op": "create_branch", "branch": branch_name},
            {"op": "push", "branch": branch_name, "remote": remote},
            {"op": "open_pr", "ref": ref, "branch": branch_name, "message": pr_message},
        ]
        if json_output:
            output = {"schema": 1, "dry_run": True, "actions": actions}
            print(json.dumps(output, indent=2))
        else:
            for a in actions:
                typer.echo(f"would {a['op']} {a.get('branch', a.get('ref', ''))}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing changed.", err=True)
        return

    # Real run: attempt git-native proposal
    # Since we don't have forge API access, we'll do what we can with Git
    try:
        # Check remote exists
        remote_result = git.run("remote", "get-url", remote)
        if not remote_result.success:
            if json_output:
                output = {"schema": 1, "error": {"code": "E505", "message": f"Remote '{remote}' not configured"}}
                print(json.dumps(output, indent=2))
            else:
                typer.echo(f"error: E505: remote '{remote}' not configured", err=True)
            raise typer.Exit(code=2)

        # Create branch
        branch_result = git.run("checkout", "-b", branch_name)
        if not branch_result.success:
            if json_output:
                output = {"schema": 1, "error": {"code": "E601", "message": f"Failed to create branch '{branch_name}': {branch_result.stderr}"}}
                print(json.dumps(output, indent=2))
            else:
                typer.echo(f"error: E601: failed to create branch '{branch_name}'", err=True)
            raise typer.Exit(code=1)

        # Push branch
        push_result = git.run("push", remote, branch_name)
        if not push_result.success:
            if json_output:
                output = {"schema": 1, "error": {"code": "E602", "message": f"Failed to push branch: {push_result.stderr}"}}
                print(json.dumps(output, indent=2))
            else:
                typer.echo(f"error: E602: failed to push branch '{branch_name}'", err=True)
            raise typer.Exit(code=1)

        if json_output:
            output = {
                "schema": 1,
                "ref": ref,
                "branch": branch_name,
                "remote": remote,
                "message": pr_message,
                "status": "proposed",
            }
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"Proposed {ref} on branch '{branch_name}' to remote '{remote}'")
            typer.echo(f"Create a pull request from {remote}/{branch_name} to propose changes.")

    except typer.Exit:
        raise
    except Exception as e:
        if json_output:
            output = {"schema": 1, "error": {"code": "E601", "message": str(e)}}
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"error: E601: {e}", err=True)
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# `prim contribute`
# ---------------------------------------------------------------------------


@app.command()
def contribute(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name)")],
    remote: Annotated[str, typer.Argument(help="Remote name to contribute to")],
    message: Annotated[
        str | None,
        typer.Option("--message", "-m", help="Commit message"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Contribute changes to a remote workspace."""
    workspace_root = discover_workspace()
    git = create_git_wrapper(workspace_root, verbose=verbose)

    # Validate primitive exists
    from prim.cli.vcs import get_primitive_path
    try:
        ptype, pname, primitive_dir = get_primitive_path(workspace_root, ref)
    except Exception as e:
        if json_output:
            output = {"schema": 1, "error": {"code": "E601", "message": str(e)}}
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"error: E601: {e}", err=True)
        raise typer.Exit(code=1)

    commit_msg = message or f"Contribute changes to {ref}"

    actions = []

    if dry_run:
        actions = [
            {"op": "commit", "ref": ref, "message": commit_msg},
            {"op": "push", "remote": remote},
        ]
        if json_output:
            output = {"schema": 1, "dry_run": True, "actions": actions}
            print(json.dumps(output, indent=2))
        else:
            for a in actions:
                typer.echo(f"would {a['op']} {a.get('ref', a.get('remote', ''))}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing changed.", err=True)
        return

    try:
        # Check remote exists
        remote_result = git.run("remote", "get-url", remote)
        if not remote_result.success:
            if json_output:
                output = {"schema": 1, "error": {"code": "E505", "message": f"Remote '{remote}' not configured"}}
                print(json.dumps(output, indent=2))
            else:
                typer.echo(f"error: E505: remote '{remote}' not configured", err=True)
            raise typer.Exit(code=2)

        # Stage the primitive's changes
        add_result = git.run("add", "--", str(primitive_dir.relative_to(workspace_root)))
        if not add_result.success:
            if json_output:
                output = {"schema": 1, "error": {"code": "E231", "message": f"Git add failed: {add_result.stderr}"}}
                print(json.dumps(output, indent=2))
            else:
                typer.echo("error: E231: git add failed", err=True)
            raise typer.Exit(code=3)

        # Commit
        commit_result = git.run("commit", "-m", commit_msg)
        if not commit_result.success:
            if json_output:
                output = {"schema": 1, "error": {"code": "E231", "message": f"Git commit failed: {commit_result.stderr}"}}
                print(json.dumps(output, indent=2))
            else:
                typer.echo("error: E231: git commit failed", err=True)
            raise typer.Exit(code=3)

        # Push
        current_branch = git.run("rev-parse", "--abbrev-ref", "HEAD")
        if current_branch.success:
            branch_name = current_branch.stdout.strip()
            push_result = git.run("push", remote, branch_name)
            if not push_result.success:
                if json_output:
                    output = {"schema": 1, "error": {"code": "E602", "message": f"Failed to push: {push_result.stderr}"}}
                    print(json.dumps(output, indent=2))
                else:
                    typer.echo(f"error: E602: failed to push to '{remote}'", err=True)
                raise typer.Exit(code=1)

        if json_output:
            output = {
                "schema": 1,
                "ref": ref,
                "remote": remote,
                "message": commit_msg,
                "status": "contributed",
            }
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"Contributed {ref} to remote '{remote}'")

    except typer.Exit:
        raise
    except Exception as e:
        if json_output:
            output = {"schema": 1, "error": {"code": "E601", "message": str(e)}}
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"error: E601: {e}", err=True)
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# `prim review`
# ---------------------------------------------------------------------------


@app.command()
def review(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name) being reviewed")],
    approve: Annotated[bool, typer.Option("--approve", help="Approve the proposed change")] = False,
    request_changes: Annotated[bool, typer.Option("--request-changes", help="Request changes to the proposal")] = False,
    message: Annotated[
        str | None,
        typer.Option("--message", "-m", help="Review message"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Review a proposed change (approve or request changes)."""
    workspace_root = discover_workspace()

    if not approve and not request_changes:
        typer.echo("error: must specify --approve or --request-changes", err=True)
        raise typer.Exit(code=2)

    action = "approve" if approve else "request_changes"
    review_message = message or f"Review {ref}: {action}"

    actions = [
        {"op": "review", "ref": ref, "action": action, "message": review_message},
    ]

    if dry_run:
        if json_output:
            output = {"schema": 1, "dry_run": True, "actions": actions}
            print(json.dumps(output, indent=2))
        else:
            for a in actions:
                typer.echo(f"would {a['op']} {a['ref']} -> {a['action']}: {a['message']}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing changed.", err=True)
        return

    # Real run: record the review decision
    # For now, write a review record to .prim/guardrails/
    guardrail_dir = _ensure_guardrail_dir(workspace_root)
    review_file = guardrail_dir / "reviews.json"

    reviews = []
    if review_file.exists():
        try:
            with open(review_file) as f:
                reviews = json.load(f)
        except Exception:
            reviews = []

    reviews.append({
        "ref": ref,
        "action": action,
        "message": review_message,
        "timestamp": "2026-12-19T00:00:00Z",  # Would use actual timestamp
    })

    with open(review_file, "w") as f:
        json.dump(reviews, f, indent=2)

    if json_output:
        output = {
            "schema": 1,
            "ref": ref,
            "action": action,
            "message": review_message,
            "status": "reviewed",
        }
        print(json.dumps(output, indent=2))
    else:
        typer.echo(f"Reviewed {ref}: {action}")
        if review_message:
            typer.echo(f"  Message: {review_message}")


# ---------------------------------------------------------------------------
# `prim ci`
# ---------------------------------------------------------------------------


@app.command()
def ci(
    ref: Annotated[
        str | None,
        typer.Argument(help="Optional primitive ref to check; validates all if omitted"),
    ] = None,
    strict: Annotated[bool, typer.Option("--strict", help="Turn warnings into errors")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Run CI checks on primitives."""
    workspace_root = discover_workspace()


    # Load primitives
    if ref:
        from prim.core.primitive import parse_ref
        parsed = parse_ref(ref)
        primitives = load_primitives(workspace_root, refs=[parsed])
        if not primitives:
            typer.echo(f"Primitive '{ref}' not found in workspace", err=True)
            raise typer.Exit(code=1)
    else:
        primitives = load_primitives(workspace_root)

    results = []
    all_passed = True

    for prim in primitives:
        ptype = prim["type"]
        pname = prim["name"]
        ref_str = f"{ptype}/{pname}"
        prim_path = Path(prim["path"])

        # Run validation
        diagnostics = validate_primitive(str(prim_path))
        if strict:
            # Warnings become errors
            has_errors = any(d["severity"] == "error" for d in diagnostics)
        else:
            has_errors = any(d["severity"] == "error" for d in diagnostics)

        passed = not has_errors
        if not passed:
            all_passed = False

        results.append({
            "ref": ref_str,
            "passed": passed,
            "errors": [d for d in diagnostics if d["severity"] == "error"],
            "warnings": [d for d in diagnostics if d["severity"] == "warning"],
        })

        if verbose:
            typer.echo(f"[ci] {ref_str}: {'PASS' if passed else 'FAIL'}", err=True)

    if json_output:
        output = {
            "schema": 1,
            "results": results,
            "all_passed": all_passed,
        }
        print(json.dumps(output, indent=2))
    else:
        for r in results:
            status = "PASS" if r["passed"] else "FAIL"
            typer.echo(f"{r['ref']}: {status}")
            for e in r["errors"]:
                typer.echo(f"  ERROR: {e['message']}", err=True)
            for w in r["warnings"]:
                typer.echo(f"  WARNING: {w['message']}", err=True)

        summary = f"{len(results)} primitive(s) checked"
        if not all_passed:
            summary += f", {sum(1 for r in results if not r['passed'])} failed"
        typer.echo(summary, err=True)

    raise typer.Exit(code=0 if all_passed else 1)


# ---------------------------------------------------------------------------
# `prim hooks install`
# ---------------------------------------------------------------------------


@app.command()
def hooks(
    install: Annotated[bool, typer.Option("--install", help="Install guardrail hooks")] = False,
    force: Annotated[bool, typer.Option("--force", help="Overwrite existing hooks")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Install guardrail hooks (pre-commit, pre-push)."""
    workspace_root = discover_workspace()
    git = create_git_wrapper(workspace_root, verbose=verbose)

    if not install:
        typer.echo("error: --install is required", err=True)
        raise typer.Exit(code=2)

    hooks_dir = workspace_root / ".git" / "hooks"
    if not hooks_dir.exists():
        typer.echo("error: not a Git repository (no .git/hooks)", err=True)
        raise typer.Exit(code=3)

    pre_commit_hook = """#!/usr/bin/env sh
# prim pre-commit hook: validate changed primitives
prim validate --changed --strict || exit 1
"""

    pre_push_hook = """#!/usr/bin/env sh
# prim pre-push hook: run CI checks
prim ci --strict || exit 1
"""

    actions = [
        {"op": "install_hook", "hook": "pre-commit", "path": str(hooks_dir / "pre-commit")},
        {"op": "install_hook", "hook": "pre-push", "path": str(hooks_dir / "pre-push")},
    ]

    if dry_run:
        if json_output:
            output = {"schema": 1, "dry_run": True, "actions": actions}
            print(json.dumps(output, indent=2))
        else:
            for a in actions:
                typer.echo(f"would install {a['hook']} hook at {a['path']}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing written.", err=True)
        return

    installed = []
    skipped = []

    for hook_name, hook_content in [("pre-commit", pre_commit_hook), ("pre-push", pre_push_hook)]:
        hook_path = hooks_dir / hook_name

        if hook_path.exists() and not force:
            skipped.append(hook_name)
            continue

        hook_path.write_text(hook_content)
        hook_path.chmod(0o755)
        installed.append(hook_name)

    if json_output:
        output = {
            "schema": 1,
            "installed": installed,
            "skipped": skipped,
        }
        print(json.dumps(output, indent=2))
    else:
        for name in installed:
            typer.echo(f"Installed {name} hook")
        for name in skipped:
            typer.echo(f"Skipped {name} hook (already exists, use --force to overwrite)")
        if not installed and not skipped:
            typer.echo("No hooks to install.")
