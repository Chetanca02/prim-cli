"""``prim init`` - Create a new prim workspace."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from prim.core.workspace import init_workspace

app = typer.Typer(help="Initialize a new prim workspace")


@app.command()
def init(
    path: Annotated[Path, typer.Argument(exists=False, help="Path to create workspace (default: .)")] = Path(),
    name: Annotated[str | None, typer.Option("--name", help="Workspace name (default: folder name)")] = None,
    platforms: Annotated[str, typer.Option("--platform", help="Comma-separated platforms, e.g. claude,kiro")] = "all",
    force: Annotated[bool, typer.Option("--force", help="Add missing files without overwriting")] = False,
    no_git: Annotated[bool, typer.Option("--no-git", help="Skip git initialization")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Report planned actions only")] = False,
):
    """Create a workspace in *path* with *prim.yaml* and folder structure."""
    if dry_run:
        # report plan
        typer.echo(f"would create  {path}/")
        typer.echo(f"would create  {path}/prim.yaml")
        typer.echo(f"would create  {path}/agents/, {path}/skills/, {path}/steering/, {path}/hooks/")
        typer.echo(f"would append {path}/.gitignore with '.prim/'")
        typer.echo(f"would write {path}/.gitattributes with '* text=auto eol=lf'")
        if not no_git:
            typer.echo(f"would run git init -b main in {path}")
        return

    init_workspace(
        path=path,
        name=name,
        platforms=platforms,
        force=force,
        no_git=no_git,
    )

    # Set up git identity for the new workspace
    if not no_git:
        import subprocess  # noqa: PLC0415  # import inside function to avoid top-level

        # Use workspace name as default if not provided
        # Name is already kebab-case per spec 001 §4.1; convert to readable form
        if name:
            # Title-case the name, preserving hyphens as spaces for readability
            git_name = name.replace("-", " ")
        else:
            # Normalize folder name: kebab-case to readable
            git_name = path.name.replace("-", " ").title()

        git_email = f"{path.name.lower().replace('-', '.')}@prim.local"

        # Set git identity - this persists in .gitconfig and is reused
        subprocess.run(
            ["git", "config", "user.name", git_name],
            cwd=path,
            capture_output=True,
            text=True,
            check=False,
        )
        subprocess.run(
            ["git", "config", "user.email", git_email],
            cwd=path,
            capture_output=True,
            text=True,
            check=False,
        )
        # Allow overriding these later via git config --global or --local
