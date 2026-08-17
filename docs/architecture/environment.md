# Development Environment Inspection

Recorded: 2026-08-16 (bootstrap). Re-run `lantern doctor` for a live view.

## Host

| Item | Value |
|---|---|
| OS | Ubuntu 24.04.2 LTS under WSL2 (kernel 6.18, WSL2) |
| Hostname | (local workstation)  |
| CPU | AMD Ryzen 9 9950X3D — 16 cores / 24 threads visible in WSL |
| RAM | 94 GiB visible in WSL (128 GB physical) |
| GPU | NVIDIA GeForce RTX 5090, 32,607 MiB VRAM |
| NVIDIA driver | 591.86 (Windows host), 590.57 (WSL) |
| CUDA | 13.1 (driver-level). `nvcc` toolkit **not** installed — no local CUDA compilation available; runtime GPU libraries (e.g. PyTorch wheels) will work. |

## Tooling

| Tool | Version | Notes |
|---|---|---|
| Python | 3.12.3 (`/usr/bin/python3`, default) | 3.10.17 and 3.11.12 also present |
| uv | 0.10.6 | chosen package/environment manager (ADR-0001) |
| pip | 25.0.1 | present; not used directly |
| Poetry | 2.1.3 | present; not used |
| Docker | 28.1.1 + Compose v2.35.1 (Docker Desktop) | available; containers are managed manually by the developer, never by automation |
| Git | 2.43.0 | |

## Storage

| Mount | Free | Notes |
|---|---|---|
| `/mnt/projects` (ext4, /dev/sdd) | 738 GB | repository + datasets live here; native Linux FS (not 9p/drvfs), safe for DuckDB/Parquet workloads |
| `/` (ext4, /dev/sdf) | 625 GB | WSL root |

## Implications for LANTERN

- Python 3.12 + uv project-local `.venv` (no system-wide installs).
- Large datasets belong under `data/` on `/mnt/projects` (ext4, plenty of space); never committed to Git.
- GPU acceleration is optional per CLAUDE.md — the core pipeline must run CPU-only; GPU-dependent components are modular extras. `lantern doctor` reports GPU status as informational (WARN when absent, never FAIL).
- Docker is available for future service needs but nothing in the foundation requires a container.
