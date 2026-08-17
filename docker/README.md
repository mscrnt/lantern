# Docker: deliberately deferred

There is no Dockerfile or compose file here on purpose.

LANTERN is a local-first, single-workstation research platform. The foundation
phase has no services, no daemons, and no deployment target: every analysis is
a CLI invocation inside the project-local `.venv/`, and reproducibility is
provided by `uv.lock`, frozen per-run configs, and the provenance system — not
by a container image. A Dockerfile today would be an unmaintained artifact
that pretends to be a supported path.

The supported way to run LANTERN is:

```bash
uv sync --all-groups
uv run lantern doctor
```

(or `scripts/bootstrap.sh`; see the top-level `README.md`).

## When this changes

Containerization becomes worth revisiting if LANTERN gains:

- a long-running service (e.g. the future local HTTP API under
  `src/lantern/api/`),
- a need to freeze a full analysis environment as a distributable image for
  external reproduction, or
- a dependency that cannot be installed cleanly with uv on the host.

Any such move is a significant architectural decision and gets an ADR under
`docs/adr/` first — it is not made by quietly adding a Dockerfile to this
directory.

## Ground rule

Containers on the development workstation are managed manually by the
developer. Tooling and coding agents must never build, run, restart, or stop
containers on their own.
