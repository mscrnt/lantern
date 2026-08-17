"""LANTERN command-line interface.

Thin typer front-end over the library packages — the CLI holds no business
logic. Entry point: ``lantern.cli.main:app`` (the ``lantern`` console script).
"""

from lantern.cli.main import app

__all__ = ["app"]
