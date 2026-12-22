"""``prim author`` - Authoring commands: new, list, show, validate."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

import typer

from prim.core.primitive import validate_primitive

app = typer.Typer(help="Authoring commands")


@app.command()
def new(
    primitive_type: Annotated[str, typer.Argument(help="Type: agent, skill, steering, hook")] = None,
    name: Annotated[str, typer.Argument(help="Primitive name (kebab-case)")] = None,
    description: Annotated[str | None, typer.Option("--description", help="Description of the primitive")] = None,
    from_ref: Annotated[str | None, typer.Option("--from", help="Copy from existing ref")] = None,
    force: Annotated[bool, typer.Option("--force", help="Allow overwriting missing entry file")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Report planned actions only")] = False,
):
    """Scaffold a new primitive from a template at version 0.1.0."""
    # Basic validation
    if not primitive_type or not name:
        typer.echo("Usage: prim new <type> <name>", err=True)
        raise typer.Exit(code=2)

    # Check for dry-run
    if dry_run:
        typer.echo(f"would create  primitives/{primitive_type}/{name}/")
        typer.echo(f"would create  primitives/{primitive_type}/{name}/{primitive_type}.md")
        typer.echo(f"description: {description or 'placeholder TODO: describe...'}")
        if from_ref:
            typer.echo(f"would copy from: {from_ref}")
            typer.echo("would reset version to 0.1.0 and drop CHANGELOG.md")
        typer.echo("would validate with possible warning W111")
        return

    # Real run - scaffold the primitive
    from prim.core.primitive import scaffold_primitive
    from prim.core.workspace import get_workspace_root

    ws_root = get_workspace_root()
    result = scaffold_primitive(
        workspace_root=ws_root,
        primitive_type=primitive_type,
        name=name,
        description=description,
        from_ref=from_ref,
        force=force,
    )

    typer.echo(f"Created {result['path']} (primitive/{primitive_type}/{name}@{result['version']})")
    # Validate and report diagnostics
    diagnostics = validate_primitive(Path(result['path']))
    if diagnostics:
        for d in diagnostics:
            typer.echo(f"  {d}", err=True)


@app.command()
def list_(
    type_filter: Annotated[str | None, typer.Option("--type", help="Filter by primitive type")] = None,
    tag_filter: Annotated[str | None, typer.Option("--tag", help="Filter by tag in primitive tags list")] = None,
    changed: Annotated[bool, typer.Option("--changed", help="Show only modified/unreleased")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """List primitives in the workspace."""
    from prim.core.primitive import load_primitives
    from prim.core.workspace import discover_workspace

    ws_root = discover_workspace()
    primitives = load_primitives(ws_root)

    # Filter by type
    if type_filter:
        primitives = [p for p in primitives if p.type == type_filter]

    # Filter by tag (check if any tag matches)
    if tag_filter:
        primitives = [p for p in primitives if tag_filter in (p.get("tags") or p.get("tag") or [])]

    if changed:
        primitives = [p for p in primitives if p.state in ("modified", "unreleased")]

    if json_output:
        import json
        output = {
            "schema": 1,
            "primitives": [
                {
                    "ref": p.ref,
                    "type": p.type,
                    "name": p.name,
                    "version": p.version,
                    "released": p.released if hasattr(p, 'released') else "-",
                    "state": p.state,
                    "description": p.description,
                    "path": p.path,
                    "tags": p.tags or [],
                }
                for p in primitives
            ],
        }
        print(json.dumps(output, indent=2))
    else:
        # Text table output
        for p in primitives:
            released = p.released if hasattr(p, 'released') else "-"
            state = p.state
            print(f"{p.type}/{p.name:20s}  {p.version:10s}  {released:12s}  {state:12s}  {p.description}")


@app.command()
def show(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name or type/name@version)")],
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """Show metadata for one primitive."""
    from prim.core.primitive import load_primitive, parse_ref

    parsed = parse_ref(ref)
    primitive = load_primitive(parsed)

    if json_output:
        import json
        # Build output similar to spec 002 §6
        output = {
            "primitive": {
                "ref": primitive.ref,
                "version": primitive.version,
                "description": primitive.description,
                "path": primitive.path,
            },
            "fields": {
                k: v for k, v in primitive.frontmatter.items() if k not in ("name", "type", "version")
            },
            "depends": [
                {"ref": d.ref, "satisfied": d.satisfied}
                for d in primitive.dependencies
            ],
            "used_by": [u.ref for u in primitive.used_by],
            "releases": primitive.releases,
            "files": [
                {"name": f.name, "size": f.stat().st_size if hasattr(f.stat(), 'st_size') else 0}
                for f in primitive.files
            ],
            "diagnostics": primitive.diagnostics,
        }
        print(json.dumps(output, indent=2))
    else:
        # Text output per spec 002 §6
        print(f"Reference: {primitive.ref}")
        print(f"Version: {primitive.version}")
        print(f"Description: {primitive.description}")
        print(f"Path: {primitive.path}")
        print()
        # Metadata fields
        print("Metadata:")
        for k, v in primitive.frontmatter.items():
            if k not in ("name", "type", "version"):
                print(f"  {k}: {v}")
        print()
        # Dependencies
        if primitive.dependencies:
            print("Dependencies:")
            for d in primitive.dependencies:
                print(f"  - {d.ref} (satisfied: {d.satisfied})")
        # Used by
        if primitive.used_by:
            print("Used by:")
            for u in primitive.used_by:
                print(f"  - {u.ref}")
        # Releases
        if primitive.releases:
            print("Releases:")
            for r in primitive.releases:
                print(f"  - {r}")
        # Files
        if primitive.files:
            print("Files:")
            for f in primitive.files:
                print(f"  - {f.name}")


@app.command()
def validate(
    ref: Annotated[str | None, typer.Argument(help="Optional primitive ref to validate; validates whole workspace if omitted")] = None,
    strict: Annotated[bool, typer.Option("--strict", help="Turn warnings into errors")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """Validate primitives against spec 001 rules."""
    from prim.core.primitive import load_primitives, parse_ref, validate_primitive
    from prim.core.workspace import discover_workspace

    ws_root = discover_workspace()

    if ref:
        # Validate only specified primitives
        parsed = parse_ref(ref)
        primitives = load_primitives(ws_root, refs=[parsed])
    else:
        primitives = load_primitives(ws_root)

    if json_output:
        import json
        all_diagnostics = []
        for p in primitives:
            prim_path = p.get("path", "")
            if prim_path:
                diags = validate_primitive(prim_path)
                for d in diags:
                    # In strict mode, treat warnings as errors
                    severity = d.get("severity", "")
                    if strict and severity == "warning":
                        severity = "error"
                    all_diagnostics.append({
                        "code": d.get("code", ""),
                        "severity": severity,
                        "ref": d.get("ref", ""),
                        "path": d.get("path", ""),
                        "line": d.get("line", 0),
                        "message": d.get("message", ""),
                    })
        output = {
            "schema": 1,
            "diagnostics": all_diagnostics,
        }
        print(json.dumps(output, indent=2))
        # Exit code: 0 if no errors, 1 if errors present
        has_errors = any(d.get("severity") == "error" for d in all_diagnostics)
        sys.exit(1 if has_errors else 0)
    else:
        # Text output per spec 002 §7
        all_diagnostics = []
        for p in primitives:
            prim_path = p.get("path", "")
            if prim_path:
                diags = validate_primitive(prim_path)
                for d in diags:
                    severity = d.get("severity", "")
                    if strict and severity == "warning":
                        severity = "error"
                    all_diagnostics.append((prim_path, {**d, "severity": severity}))

        # Sort by path then line
        all_diagnostics.sort(key=lambda x: (x[0] or "", x[1].get("line", 0) if isinstance(x[1], dict) else 0))

        for path, d in all_diagnostics:
            if isinstance(d, dict):
                code = d.get("code", "")
                path_str = d.get("path", "")
                line = d.get("line", 0)
                message = d.get("message", "")
                print(f"{code}  {path_str}:{line}  {message}")
            else:
                print(f"unknown diagnostic: {d}")

        # Summary
        error_count = sum(1 for d in all_diagnostics if isinstance(d[1], dict) and d[1].get("severity") == "error")
        warning_count = sum(1 for d in all_diagnostics if isinstance(d[1], dict) and d[1].get("severity") == "warning")
        print(f"\n{len(primitives)} primitives checked, {error_count} error{'s' if error_count != 1 else ''}, {warning_count} warning{'s' if warning_count != 1 else ''}")

        # Exit code
        has_errors = any(isinstance(d[1], dict) and d[1].get("severity") == "error" for d in all_diagnostics)
        sys.exit(1 if has_errors else 0)
