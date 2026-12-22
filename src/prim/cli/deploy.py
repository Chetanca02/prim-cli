"""``prim deploy`` - Deploy adapters: Claude Code, Kiro, Cursor, Copilot.

Per spec 008.
"""

import json
import subprocess
import shutil
from pathlib import Path
from typing import Annotated
from typing import Any

import typer

from prim.core.workspace import discover_workspace
from prim.core.git import create_git_wrapper
from prim.core.primitive import load_primitives

app = typer.Typer(help="Deploy adapters: Claude Code, Kiro, Cursor, Copilot")

# ---------------------------------------------------------------------------
# Helper: read prim.yaml for platforms
# ---------------------------------------------------------------------------

def _read_platforms(workspace_root: Path) -> list[str]:
    prim_yaml = workspace_root / "prim.yaml"
    if not prim_yaml.exists():
        return []
    import yaml
    with open(prim_yaml) as f:
        data = yaml.safe_load(f) or {}
    return data.get("platforms", []) or []


def _has_all(platforms: list[str]) -> bool:
    return "all" in platforms


# ---------------------------------------------------------------------------
# `prim deploy`
# ---------------------------------------------------------------------------

@app.command()
def deploy(
    platform: Annotated[
        str | None,
        typer.Option("--platform", help="Deploy to a specific platform (claude, kiro, cursor, copilot)"),
    ] = None,
    typ: Annotated[
        str | None,
        typer.Option("--type", help="Deploy only primitives of this type (agent, skill, steering, hook)"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned deployments without writing files")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Deploy primitives to AI tool native formats."""
    workspace_root = discover_workspace()
    platforms = _read_platforms(workspace_root)

    # Determine target platforms
    if platform:
        target_platforms = [platform]
    elif _has_all(platforms):
        target_platforms = ["claude", "kiro", "cursor", "copilot"]
    else:
        target_platforms = platforms

    if not target_platforms:
        if json_output:
            output = {"schema": 1, "errors": ["no platforms configured"]}
            print(json.dumps(output, indent=2))
        else:
            typer.echo("error: no platforms configured. Set platforms in prim.yaml.", err=True)
        raise typer.Exit(code=1)

    # Discover primitives in workspace
    all_primitives = load_primitives(workspace_root)

    # Filter by type if specified
    primitives = all_primitives
    if typ:
        primitives = [p for p in primitives if p["type"] == typ]

    # For each platform, collect primitives to deploy
    results: dict[str, dict] = {}

    for plat in target_platforms:
        plat_primitives: list[dict] = []
        for prim in primitives:
            # Per-primitive platforms (spec 001 §4)
            p_platforms = prim.get("platforms", [])
            if not p_platforms or plat in p_platforms:
                plat_primitives.append(prim)

        results[plat] = {"primitives": plat_primitives, "deployed": []}

        # Deploy each primitive
        for prim in plat_primitives:
            ptype = prim["type"]
            pname = prim["name"]
            prim_path = Path(prim["path"])
            ref = f"{ptype}/{pname}"

            if dry_run:
                results[plat]["deployed"].append(
                    {
                        "ref": ref,
                        "status": "would_deploy",
                        "version": prim["version"],
                    }
                )
                if verbose:
                    typer.echo(
                        f"[deploy] Would deploy {ref}@{prim['version']} to {plat}",
                        err=True,
                    )
                continue

            # Deploy based on platform type
            try:
                if plat == "claude":
                    _deploy_claude(primitive_dir=prim_path, ptype=ptype, pname=pname,
                                   version=prim["version"], results=results, plat=plat)
                elif plat == "kiro":
                    _deploy_kiro(primitive_dir=prim_path, ptype=ptype, pname=pname,
                                 version=prim["version"], results=results, plat=plat)
                elif plat == "cursor":
                    _deploy_cursor(primitive_dir=prim_path, ptype=ptype, pname=pname,
                                   version=prim["version"], results=results, plat=plat)
                elif plat == "copilot":
                    _deploy_copilot(primitive_dir=prim_path, ptype=ptype, pname=pname,
                                    version=prim["version"], results=results, plat=plat)
                else:
                    results[plat]["deployed"].append(
                        {"ref": ref, "status": "unsupported_platform", "error": plat}
                    )
            except Exception as e:
                results[plat]["deployed"].append(
                    {"ref": ref, "status": "error", "error": str(e)}
                )

            if verbose:
                typer.echo(
                    f"Deployed {ref}@{prim['version']} to {plat}",
                    err=True,
                )

    if dry_run:
        if json_output:
            output = {
                "schema": 1,
                "dry_run": True,
                "platforms": target_platforms,
                "results": results,
            }
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"Dry run: would deploy to {', '.join(target_platforms)}")
            for plat, data in results.items():
                typer.echo(f"  {plat}: {len(data['deployed'])} primitives would be deployed")
        return

    if json_output:
        output = {"schema": 1, "platforms": target_platforms, "results": results}
        print(json.dumps(output, indent=2))
    else:
        typer.echo(f"Deployed to {', '.join(target_platforms)}")
        for plat, data in results.items():
            typer.echo(f"  {plat}: {len(data['deployed'])} primitives deployed")


def _deploy_claude(primitive_dir: Path, ptype: str, pname: str, version: str,
                   results: dict, plat: str) -> None:
    """Deploy to Claude Code format (.claude/)."""
    import shutil
    claude_dir = Path(".claude")
    claude_dir.mkdir(parents=True, exist_ok=True)

    if ptype == "agent":
        agent_file = claude_dir / "agents" / f"{pname}.md"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        content = (
            f"# {pname}@{version}\n"
            f"\n"
            f"**Version**: {version}\n"
            f"\n"
            f"---"
        )
        if agent_file.exists():
            tag_info = "updated"
        else:
            tag_info = "created"
        agent_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": tag_info, "path": str(agent_file)})

    elif ptype == "skill":
        skill_dir = claude_dir / "skills" / pname
        skill_dir.mkdir(parents=True, exist_ok=True)
        src = primitive_dir / "SKILL.md"
        if src.exists():
            shutil_dest = skill_dir / "SKILL.md"
            shutil.copy2(str(src), str(shutil_dest))
            results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "copied", "path": str(shutil_dest)})
        else:
            results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "no_skill_md"})


def _deploy_kiro(primitive_dir: Path, ptype: str, pname: str, version: str,
                 results: dict, plat: str) -> None:
    """Deploy to Kiro format (.kiro/)."""
    kiro_dir = Path(".kiro")
    kiro_dir.mkdir(parents=True, exist_ok=True)

    if ptype == "steering":
        steering_dir = kiro_dir / "steering"
        steering_dir.mkdir(parents=True, exist_ok=True)
        content = (
            f"# {pname}\n"
            f"\n"
            f"**Type**: steering\n"
            f"**Inclusion**: always\n"
            f"\n"
            f"Guidance text for {pname}"
        )
        steering_file = steering_dir / f"{pname}.md"
        steering_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "created", "path": str(steering_file)})

    elif ptype == "agent":
        agent_file = kiro_dir / "agents" / f"{pname}.md"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        content = (
            f"# {pname}@{version}\n"
            f"System prompt for {pname} agent.\n"
            f"Version: {version}"
        )
        agent_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "created", "path": str(agent_file)})


def _deploy_cursor(primitive_dir: Path, ptype: str, pname: str, version: str,
                   results: dict, plat: str) -> None:
    """Deploy to Cursor format (.cursor/)."""
    cursor_dir = Path(".cursor")
    cursor_dir.mkdir(parents=True, exist_ok=True)

    if ptype == "agent":
        agent_file = cursor_dir / "agents" / f"{pname}.md"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        content = (
            f"# {pname}\n"
            f"\n"
            f"Agent definition for Cursor.\n"
            f"\n"
            f"**Version**: {version}"
        )
        agent_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "created", "path": str(agent_file)})

    elif ptype == "steering":
        rules_dir = cursor_dir / "rules"
        rules_dir.mkdir(parents=True, exist_ok=True)
        content = (
            f"# {pname}\n"
            f"\n"
            f"Cursor rules for {pname}.\n"
            f"\n"
            f"**Version**: {version}"
        )
        rules_file = rules_dir / f"{pname}.md"
        rules_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "created", "path": str(rules_file)})


def _deploy_copilot(primitive_dir: Path, ptype: str, pname: str, version: str,
                    results: dict, plat: str) -> None:
    """Deploy to GitHub Copilot format (.github/)."""
    github_dir = Path(".github")
    github_dir.mkdir(parents=True, exist_ok=True)

    if ptype == "agent":
        agent_dir = github_dir / "copilot-agents"
        agent_dir.mkdir(parents=True, exist_ok=True)
        agent_file = agent_dir / f"{pname}.md"
        content = (
            f"# {pname}@v{version}\n"
            f"GitHub Copilot agent definition.\n"
            f"Version: {version}"
        )
        agent_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "copied", "path": str(agent_file)})

    elif ptype == "skill":
        skill_dir = github_dir / "copilot-skills"
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file = skill_dir / f"{pname}.md"
        content = (
            f"# {pname}@v{version}\n"
            f"GitHub Copilot skill definition.\n"
            f"Version: {version}"
        )
        skill_file.write_text(content)
        results["deployed"].append({"ref": f"{ptype}/{pname}", "status": "copied", "path": str(skill_file)})