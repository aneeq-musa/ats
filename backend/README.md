# ATS backend

The Python data service: REST, MCP, SDK and CLI over Postgres and Parquet. To run the whole application, follow [the root README](../README.md).

## Layout

| Path | Contents |
| --- | --- |
| `src/atsdata/` | The service |
| `tests/` | Tests and recorded vendor responses |
| `config/` | Providers, consumers, datasets and other settings |
| `scripts/` | Setup and maintenance scripts |
| `probes/`, `phase0/` | Vendor investigation scripts |
| `docs/` | [Runbook](docs/RUNBOOK.md), [system overview](docs/SYSTEM_OVERVIEW.md) and records |
| `Dockerfile` | Image for the `app`, `worker` and `gateway` services |

## Local development

Run Python commands **from `backend/`**: configuration and test paths are relative to it. `.env` and `data/` stay in the repository root and are found from here.

```bash
cd backend
```

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.lock && .venv/bin/pip install --no-deps -e .
```

Tests need their own Postgres on 127.0.0.1:55432. Never point them at the application database.

```bash
docker run -d --name ats-postgres-test -e POSTGRES_PASSWORD=ats_local_test -e POSTGRES_DB=ats -p 127.0.0.1:55432:5432 postgres:17.7-bookworm
```

```bash
.venv/bin/ruff check src tests && .venv/bin/mypy && .venv/bin/lint-imports && .venv/bin/pytest -m 'not live'
```

Live tests call real vendor endpoints:

```bash
ATS_LIVE_TESTS=1 .venv/bin/pytest tests/contract -m live
```

To exercise both MCP transports against Compose:

```bash
.venv/bin/python scripts/smoke_mcp.py
```
