"""prim CLI package - subcommands for Agent Primitives version control.

Each submodule (init.py, author.py, vcs.py, release.py) defines its own
``app = typer.Typer()`` at module level.  This package registers them using
relative imports so there is no circular import.

After the package is imported, ``from prim.cli import app`` returns the top-level
command collection.
"""

import typer

# Import each submodule's ``app`` via relative imports.
# These resolve to ``prim.cli.init.app``, ``prim.cli.author.app``, etc.
from . import author, collab, deploy, dist, init, release, remote, vcs

# Build the top-level Typer instance and register every sub‑Typer.
app = typer.Typer(help="Git-backed CLI for version control and collaboration on Agent Primitives")

app.command(name="init", help="Create a new prim workspace")(init.init)
app.add_typer(author.app, name="author", help="Authoring commands: new, list, show, validate")
app.add_typer(vcs.app, name="vcs", help="Git wrapper: status, diff, log, versions, restore, commit")
app.add_typer(release.app, name="release", help="Versioning and releases: bump, release")
app.add_typer(remote.app, name="remote", help="Remote management: add, list, remove remotes")
app.add_typer(collab.app, name="collab", help="Collaboration: propose, contribute, review, ci, hooks install")
app.add_typer(dist.app, name="dist", help="Distribution: install, update, lockfile, changelog")
app.add_typer(deploy.app, name="deploy", help="Deploy adapters: Claude Code, Kiro, Cursor, Copilot")
