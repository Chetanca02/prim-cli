"""Workspace discovery and management for prim.

Handles finding the workspace root, loading prim.yaml, and creating the
folder structure for primitives.
"""

from __future__ import annotations

from pathlib import Path

import yaml


def discover_workspace(start: Path | None = None) -> Path:
    """Find the workspace root by walking up from *start*.

    The workspace root is the nearest directory, starting at *start* and
    walking up to the filesystem root, that contains ``prim.yaml``.

    Raises ``typer.Exit`` with code 2 if no workspace is found.
    """
    if start is None:
        start = Path.cwd()

    current = start.resolve()
    while True:
        if (current / "prim.yaml").exists():
            return current
        # Stop at filesystem root
        parent = current.parent
        if parent == current:
            # Reached root without finding prim.yaml
            from typer import Exit, echo

            echo("error: not a prim workspace (no prim.yaml found). Run 'prim init'.", err=True)
            raise Exit(code=2)
        current = parent


def init_workspace(
    path: Path,
    name: str | None = None,
    platforms: str = "all",
    force: bool = False,
    no_git: bool = False,
) -> Path:
    """Initialize a new prim workspace at *path*.

    Creates:
    - *path/prim.yaml* (manifest)
    - *path/agents/, path/skills/, path/steering/, path/hooks/ folders
    - *path/.gitignore* entry for ``.prim/``
    - *path/.gitattributes* with ``* text=auto eol=lf``
    - Git repo (unless ``--no-git``)

    Returns the workspace ``Path``.
    """
    path = path.resolve()

    # If prim.yaml exists and not --force: error
    if path.joinpath("prim.yaml").exists() and not force:
        from typer import Exit, echo

        echo(f"error: already a prim workspace (prim.yaml exists at {path}). Use --force to add missing files.", err=True)
        raise Exit(code=2)

    # Determine workspace name
    if name is None:
        # Normalise folder name to kebab-case
        folder_name = path.name.lower()
        # Simple kebab-case normalization: replace spaces/underscores with hyphens
        import re
        folder_name = re.sub(r"[_\s]+", "-", folder_name).strip("-")
        if not folder_name or folder_name in ("prim", "all", "none"):
            from typer import Exit, echo
            echo(
                f"error: cannot determine workspace name from folder '{path.name}'. Use --name.",
                err=True,
            )
            raise Exit(code=2)
        name = folder_name

    # Write prim.yaml
    platforms_parsed = parse_platforms(platforms)
    prim_yaml_content = {
        "schema": 1,
        "name": name,
        "description": f"{name}'s shared agents and skills",
        "default_branch": "main",
        "paths": {
            "agent": "agents",
            "skill": "skills",
            "steering": "steering",
            "hook": "hooks",
        },
        "platforms": platforms_parsed if platforms_parsed else [],  # empty = all
    }

    with open(path / "prim.yaml", "w") as f:
        yaml.dump(prim_yaml_content, f, default_flow_style=False, sort_keys=False)

    # Create folder structure
    for folder in ["agents", "skills", "steering", "hooks"]:
        (path / folder).mkdir(parents=True, exist_ok=True)
        # Add .gitkeep
        gitkeep = path / folder / ".gitkeep"
        if not gitkeep.exists():
            gitkeep.write_text("")

    # Update .gitignore
    gitignore_path = path / ".gitignore"
    prim_entry = ".prim/"
    if gitignore_path.exists():
        content = gitignore_path.read_text()
        if prim_entry not in content:
            with open(gitignore_path, "a") as f:
                f.write(f"\n{prim_entry}")
    else:
        gitignore_path.write_text(f"{prim_entry}\n")

    # Update .gitattributes
    gitattrs_path = path / ".gitattributes"
    eol_line = "* text=auto eol=lf\n"
    if gitattrs_path.exists():
        content = gitattrs_path.read_text()
        if eol_line not in content:
            with open(gitattrs_path, "a") as f:
                f.write(eol_line)
    else:
        gitattrs_path.write_text(eol_line)

    # Initialize Git repo
    if not no_git:
        import subprocess  # noqa: PLC0415  # import inside function to avoid top-level
        try:
            result = subprocess.run(
                ["git", "init", "-b", "main"],
                cwd=path,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                from typer import Exit, echo
                echo(f"warning: git init returned {result.returncode}: {result.stderr}", err=True)
        except FileNotFoundError:
            from typer import Exit, echo
            echo("error: git not found on PATH. Use --no-git to skip.", err=True)
            raise Exit(code=3)

    return path


def parse_platforms(platforms_str: str) -> list[str] | None:
    """Parse a comma-separated platform string.

    Returns a list of valid platform names, or ``None`` if the special
    value ``all`` is given (which means omit the key, i.e. all platforms).
    """
    parts = [p.strip() for p in platforms_str.split(",")]
    valid = {"claude", "kiro", "cursor", "copilot", "all"}
    lowered = [p.lower() for p in parts]

    if "all" in lowered and len(lowered) == 1:
        return None  # "all" alone means omit the key

    # Drop duplicates, keep order
    seen = set()
    result = []
    for p in lowered:
        if p in valid and p not in seen:
            seen.add(p)
            result.append(p)
    if not result:
        return None
    return result


def get_workspace_root() -> Path:
    """Get the workspace root by discovering it from the current directory."""
    return discover_workspace()

