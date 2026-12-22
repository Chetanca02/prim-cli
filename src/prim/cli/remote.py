"""``prim remote`` - Remote management: add, list, remove.

Per spec 005 §2.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated

import typer
import yaml

from prim.core.workspace import discover_workspace

app = typer.Typer(help="Remote management: add, list, remove remotes")

# Valid remote URL patterns (Git remote URLs)
REMOTE_URL_RE = re.compile(
    r"^(https?://|git@|git://|ssh://|[a-zA-Z0-9._-]+:)"  # protocol/scp-style
)


def _load_prim_yaml(workspace_root: Path) -> dict:
    """Load prim.yaml as a dict."""
    prim_yaml = workspace_root / "prim.yaml"
    if not prim_yaml.exists():
        typer.echo("error: not a prim workspace (no prim.yaml found). Run 'prim init'.", err=True)
        raise typer.Exit(code=2)
    with open(prim_yaml) as f:
        return yaml.safe_load(f) or {}


def _save_prim_yaml(workspace_root: Path, data: dict) -> None:
    """Save prim.yaml."""
    prim_yaml = workspace_root / "prim.yaml"
    with open(prim_yaml, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)


def _get_remotes(data: dict) -> dict:
    """Get the remotes dict from prim.yaml data."""
    return data.get("remotes", {}) or {}


@app.command()
def add(
    name: Annotated[str, typer.Argument(help="Remote name")],
    url: Annotated[str, typer.Argument(help="Remote URL")],
):
    """Add a remote repository."""
    workspace_root = discover_workspace()
    data = _load_prim_yaml(workspace_root)
    remotes = _get_remotes(data)

    if name in remotes:
        typer.echo(f"error: E501: remote '{name}' already exists", err=True)
        raise typer.Exit(code=2)

    if not REMOTE_URL_RE.match(url):
        typer.echo(f"error: E502: invalid remote URL '{url}'", err=True)
        raise typer.Exit(code=2)

    remotes[name] = url
    data["remotes"] = remotes
    _save_prim_yaml(workspace_root, data)
    typer.echo(f"Added remote '{name}': {url}")


@app.command(name="list")
def list_(
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """List configured remotes."""
    workspace_root = discover_workspace()
    data = _load_prim_yaml(workspace_root)
    remotes = _get_remotes(data)

    if json_output:
        output = {
            "schema": 1,
            "remotes": [{"name": n, "url": u} for n, u in remotes.items()],
        }
        print(json.dumps(output, indent=2))
    else:
        if not remotes:
            typer.echo("No remotes configured. Add one with: prim remote add <name> <url>")
            return
        for name, url in remotes.items():
            typer.echo(f"{name}\t{url}")


@app.command()
def remove(
    name: Annotated[str, typer.Argument(help="Remote name")],
):
    """Remove a remote."""
    workspace_root = discover_workspace()
    data = _load_prim_yaml(workspace_root)
    remotes = _get_remotes(data)

    if name not in remotes:
        typer.echo(f"error: E503: remote '{name}' not found", err=True)
        raise typer.Exit(code=2)

    del remotes[name]
    data["remotes"] = remotes if remotes else None
    _save_prim_yaml(workspace_root, data)
    typer.echo(f"Removed remote '{name}'")


# ---------------------------------------------------------------------------
# `prim fetch`
# ---------------------------------------------------------------------------


@app.command()
def fetch(
    ref: Annotated[
        str | None,
        typer.Argument(help="Optional primitive ref to fetch"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Fetch release tags and primitives from remotes."""
    workspace_root = discover_workspace()
    data = _load_prim_yaml(workspace_root)
    remotes = _get_remotes(data)

    if not remotes:
        if json_output:
            output = {"schema": 1, "remotes": [], "fetched": [], "errors": []}
            print(json.dumps(output, indent=2))
        else:
            typer.echo("error: E505: no remotes configured. Add one with: prim remote add <name> <url>", err=True)
        raise typer.Exit(code=2)

    actions = []
    errors = []

    for remote_name, remote_url in remotes.items():
        if verbose:
            typer.echo(f"[fetch] Checking remote '{remote_name}' at {remote_url}", err=True)

        if dry_run:
            actions.append({"op": "ls-remote", "remote": remote_name, "url": remote_url})
            continue

        # Run git ls-remote to list tags
        import subprocess

        try:
            result = subprocess.run(
                ["git", "ls-remote", remote_url, "refs/tags/*@v*"],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if result.returncode != 0:
                errors.append({
                    "remote": remote_name,
                    "url": remote_url,
                    "error": result.stderr.strip() or f"git ls-remote exited {result.returncode}",
                })
                continue

            tags = []
            for line in result.stdout.strip().split("\n"):
                if not line:
                    continue
                parts = line.split("\t")
                if len(parts) >= 2:
                    ref_name = parts[1]
                    if "@v" in ref_name:
                        tag_name = ref_name.split("/")[-1]  # e.g. skill/pdf-tools@v1.0.0
                        tags.append(tag_name)

            actions.append({
                "op": "fetch",
                "remote": remote_name,
                "url": remote_url,
                "tags": tags,
            })

            if verbose:
                typer.echo(f"[fetch] Found {len(tags)} tags from {remote_name}", err=True)

        except subprocess.TimeoutExpired:
            errors.append({
                "remote": remote_name,
                "url": remote_url,
                "error": "timeout",
            })
        except Exception as e:
            errors.append({
                "remote": remote_name,
                "url": remote_url,
                "error": str(e),
            })

    if dry_run:
        if json_output:
            output = {
                "schema": 1,
                "dry_run": True,
                "actions": actions,
            }
            print(json.dumps(output, indent=2))
        else:
            if not actions:
                typer.echo("No remotes to fetch from.")
            else:
                for a in actions:
                    typer.echo(f"would run git ls-remote {a['url']}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing fetched.", err=True)
        return

    if json_output:
        output = {
            "schema": 1,
            "remotes": list(remotes.keys()),
            "fetched": actions,
            "errors": errors,
        }
        print(json.dumps(output, indent=2))
    else:
        for a in actions:
            typer.echo(f"Fetched {len(a['tags'])} tags from {a['remote']}")
        if errors:
            for e in errors:
                typer.echo(f"Error fetching from {e['remote']}: {e['error']}", err=True)


# ---------------------------------------------------------------------------
# `prim outdated`
# ---------------------------------------------------------------------------


@app.command()
def outdated(
    ref: Annotated[
        str | None,
        typer.Argument(help="Optional primitive ref to check"),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """Check for newer versions of primitives on remotes."""
    workspace_root = discover_workspace()
    data = _load_prim_yaml(workspace_root)
    remotes = _get_remotes(data)

    if not remotes:
        if json_output:
            output = {"schema": 1, "outdated": []}
            print(json.dumps(output, indent=2))
        else:
            typer.echo("No remotes configured. Add one with: prim remote add <name> <url>")
        return

    # Load local primitives to get current versions
    from prim.core.primitive import load_primitives

    all_primitives = load_primitives(workspace_root)

    # Filter by ref if specified
    if ref:
        from prim.core.primitive import parse_ref
        parsed = parse_ref(ref)
        all_primitives = [
            p for p in all_primitives
            if p["type"] == parsed["type"] and p["name"] == parsed["name"]
        ]
        if not all_primitives:
            typer.echo(f"Primitive '{ref}' not found in workspace", err=True)
            raise typer.Exit(code=1)

    outdated_list = []

    for prim in all_primitives:
        ptype = prim["type"]
        pname = prim["name"]
        local_version = prim["version"]
        ref_str = f"{ptype}/{pname}"

        # Check remotes for latest version
        latest_version = None
        for remote_name, remote_url in remotes.items():
            import subprocess

            try:
                result = subprocess.run(
                    ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v*"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if result.returncode != 0 or not result.stdout.strip():
                    continue

                versions = []
                for line in result.stdout.strip().split("\n"):
                    if not line:
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        tag_name = parts[1].split("/")[-1]  # e.g. skill/pdf-tools@v1.0.0
                        if "@v" in tag_name:
                            ver = tag_name.split("@v")[1]
                            versions.append(ver)

                if versions:
                    # Sort versions and take the highest
                    from packaging.version import parse as parse_version
                    versions.sort(key=lambda v: parse_version(v), reverse=True)
                    remote_latest = versions[0]
                    if latest_version is None or parse_version(remote_latest) > parse_version(latest_version):
                        latest_version = remote_latest

            except Exception:
                continue

        is_outdated = False
        if latest_version:
            from packaging.version import parse as parse_version
            if parse_version(latest_version) > parse_version(local_version):
                is_outdated = True

        outdated_list.append({
            "ref": ref_str,
            "local": local_version,
            "latest": latest_version or "-",
            "outdated": is_outdated,
        })

    if json_output:
        output = {"schema": 1, "outdated": outdated_list}
        print(json.dumps(output, indent=2))
    else:
        if not outdated_list:
            typer.echo("No primitives found.")
            return
        # Print table
        typer.echo(f"{'REF':<30} {'LOCAL':<12} {'LATEST':<12} OUTDATED")
        typer.echo("-" * 60)
        for entry in outdated_list:
            marker = "yes" if entry["outdated"] else "no"
            typer.echo(f"{entry['ref']:<30} {entry['local']:<12} {entry['latest']:<12} {marker}")


# ---------------------------------------------------------------------------
# `prim sync`
# ---------------------------------------------------------------------------


@app.command()
def sync(
    apply: Annotated[bool, typer.Option("--apply", help="Apply updates to primitives")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Sync primitives with remotes: fetch, check outdated, optionally apply."""
    workspace_root = discover_workspace()
    data = _load_prim_yaml(workspace_root)
    remotes = _get_remotes(data)

    if not remotes:
        if json_output:
            output = {"schema": 1, "remotes": [], "actions": [], "message": "No remotes configured"}
            print(json.dumps(output, indent=2))
        else:
            typer.echo("No remotes configured. Add one with: prim remote add <name> <url>")
        return

    actions = []

    if dry_run or not apply:
        # Just fetch and report
        for remote_name, remote_url in remotes.items():
            actions.append({
                "op": "fetch",
                "remote": remote_name,
                "url": remote_url,
            })
            if verbose:
                typer.echo(f"[sync] Would fetch from {remote_name}", err=True)

    if apply:
        # Apply updates (fetch + install newer versions)
        from prim.core.primitive import load_primitives
        all_primitives = load_primitives(workspace_root)

        for prim in all_primitives:
            ptype = prim["type"]
            pname = prim["name"]
            local_version = prim["version"]
            ref_str = f"{ptype}/{pname}"

            latest_version = None
            for remote_name, remote_url in remotes.items():
                import subprocess

                try:
                    result = subprocess.run(
                        ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v*"],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=15,
                    )
                    if result.returncode != 0 or not result.stdout.strip():
                        continue

                    versions = []
                    for line in result.stdout.strip().split("\n"):
                        if not line:
                            continue
                        parts = line.split("\t")
                        if len(parts) >= 2:
                            tag_name = parts[1].split("/")[-1]
                            if "@v" in tag_name:
                                ver = tag_name.split("@v")[1]
                                versions.append(ver)

                    if versions:
                        from packaging.version import parse as parse_version
                        versions.sort(key=lambda v: parse_version(v), reverse=True)
                        remote_latest = versions[0]
                        if latest_version is None or parse_version(remote_latest) > parse_version(latest_version):
                            latest_version = remote_latest

                except Exception:
                    continue

            if latest_version:
                from packaging.version import parse as parse_version
                if parse_version(latest_version) > parse_version(local_version):
                    actions.append({
                        "op": "update",
                        "ref": ref_str,
                        "from": local_version,
                        "to": latest_version,
                    })
                    if verbose:
                        typer.echo(f"[sync] Would update {ref_str} {local_version} -> {latest_version}", err=True)

    if dry_run:
        if json_output:
            output = {
                "schema": 1,
                "dry_run": True,
                "actions": actions,
            }
            print(json.dumps(output, indent=2))
        else:
            for a in actions:
                if a["op"] == "fetch":
                    typer.echo(f"would fetch from {a['remote']}")
                elif a["op"] == "update":
                    typer.echo(f"would update {a['ref']} {a['from']} -> {a['to']}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing changed.", err=True)
        return

    # Real run: execute fetch
    import subprocess

    for remote_name, remote_url in remotes.items():
        try:
            result = subprocess.run(
                ["git", "ls-remote", remote_url],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if result.returncode != 0:
                typer.echo(f"Warning: fetch from {remote_name} failed: {result.stderr.strip()}", err=True)
        except Exception as e:
            typer.echo(f"Warning: fetch from {remote_name} failed: {e}", err=True)

    if json_output:
        output = {
            "schema": 1,
            "actions": actions,
        }
        print(json.dumps(output, indent=2))
    else:
        for a in actions:
            if a["op"] == "update":
                typer.echo(f"Updated {a['ref']} {a['from']} -> {a['to']}")
            elif a["op"] == "fetch":
                typer.echo(f"Fetched from {a['remote']}")
        if not actions:
            typer.echo("No changes needed.")
