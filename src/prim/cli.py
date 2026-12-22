"""prim CLI entry point.

Provides the ``prim`` command line tool.

Usage:
    prim --help
    prim init
    prim new skill pdf-tools
    prim status
    prim list
    prim show skill/pdf-tools
    prim validate
    prim bump skill/pdf-tools patch
    prim release skill/pdf-tools
"""

from __future__ import annotations

from prim.cli import app

app()
