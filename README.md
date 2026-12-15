# marketplace-cad-worker

CAD worker of the parametric marketplace. It claims `GENERATE_CAD_PDF` jobs from the backend internal HTTP API, produces a PDF and uploads it. This repository holds the **mock worker** (task C1), which implements the CAD contract without Autodesk Inventor so that backend, frontend and CI can run end to end. The real Inventor executor is task C2 (later, Windows only).

The mock PDF is a placeholder. It is **not** a technical drawing and carries that banner.

Design: `docs/phase3/03-cad-and-email-contracts.md` in the platform repository (`marketplace_proj`). Contract schemas: `src/mock_worker/contract/schemas/` (copies, see `SOURCE.md` there). Agent rules: `.kiro/steering/cad-worker.md`.

Besides the mock worker, `tools/` holds the build123d model generators and the **catalog-builder** (batch 3D catalogue + S3 upload). The catalog-builder also exposes an **on-demand GLB service** (`catalog-ondemand-service`): when the user picks a free `largo`/`ancho` that is not a pre-generated combination, the backend calls `POST /ondemand/model` and the service builds that one GLB, caches it in S3 under `catalog/ondemand/<group>/<key>.glb` and returns its key. See `tools/catalog-builder/README.md` ("Servicio HTTP on-demand") and the `ONDEMAND_*`/`S3_*` variables in `.env.example`.

## How it works

```text
claim (POST .../jobs/claim)  ->  validate job  ->  executor.execute(job)  ->  upload (POST .../jobs/{id}/result)
        204: wait POLL_INTERVAL_SECONDS            heartbeat thread every HEARTBEAT_INTERVAL_SECONDS meanwhile
```

| Module (`src/mock_worker/`) | Role |
|---|---|
| `contract/` | Typed job model and JSON Schema validation of jobs and results (`schemas/`) |
| `client.py` | Backend HTTP client: bearer credential, timeouts, claim, heartbeat, multipart result upload with retry |
| `executor.py` | `Executor` Protocol: `execute(job) -> ExecutionOutcome(result, pdf)` |
| `mock_executor.py`, `pdf.py` | Mock implementation: allowlist, delay, failure injection, one-page PDF, idempotency cache |
| `worker.py` | Main loop, heartbeat thread, backoff, shutdown |
| `config.py`, `main.py` | Settings from the environment, signals, wiring |

## Settings

Environment variables. A local `.env` file (git-ignored, start from `.env.example`) fills in what the process environment does not set. Values are validated at startup: every problem is listed and the process exits with code 2. Messages name the variable and never print a value. The credential is never logged.

| Variable | Default | Meaning |
|---|---|---|
| `BACKEND_INTERNAL_URL` | required | Base of the internal API, for example `http://backend:8000/api/v1/internal/cad` |
| `CAD_WORKER_API_KEY` | required | Bearer credential, must equal the backend's `CAD_WORKER_API_KEY` |
| `CAD_WORKER_ID` | required | Worker id. Sent in the claim and written to `metadata.worker_id` of every result |
| `CAD_CONTRACT_VERSION` | `1.0` | Contract version this worker speaks (`MAJOR.MINOR`). Only MAJOR 1 is supported |
| `POLL_INTERVAL_SECONDS` | `3` | Wait after a claim that returned 204 |
| `HEARTBEAT_INTERVAL_SECONDS` | `30` | Heartbeat period while a job runs (extra setting, not in the platform env example) |
| `LOG_LEVEL` | `INFO` | Extra setting |
| `WORKER_MODE` | `mock` | Only `mock` is accepted. The real executor is task C2, any other value is refused at startup |
| `MOCK_CAD_DELAY_SECONDS` | `2` | Simulated work time |
| `MOCK_CAD_FAIL_MODE` | `none` | `none`, `retryable`, `permanent`, `random:<p>`, `slow` (see below) |
| `MOCK_TEMPLATE_ALLOWLIST` | `interior-study,exterior-study,music-box,drone-chassis` | Template ids this worker accepts |

## Running locally

```bash
uv sync
cp .env.example .env        # edit BACKEND_INTERNAL_URL and CAD_WORKER_API_KEY
uv run python -m mock_worker
```

With Docker (the platform Compose file builds this image and runs `python -m mock_worker`):

```bash
docker build -t marketplace-cad-worker .
docker run --rm --env-file .env marketplace-cad-worker
```

Stop it with SIGTERM or Ctrl+C: the current job is finished and uploaded, then the process exits with code 0. A `slow` job can take two minutes, so give the container a stop timeout longer than that (`docker stop -t 150`) if you test that mode.

## Mock behavior

1. The claimed payload is checked against `cad-job.schema.json`. A job whose contract MAJOR is not supported is ignored with a warning and nothing is reported (the backend does not hand those out, and its lock timeout would requeue the job). A payload that fails the schema is reported as a non-retryable `INVALID_PARAMETER` failure.
2. `product.template_id` is only looked up in `MOCK_TEMPLATE_ALLOWLIST`. An unknown id returns `UNKNOWN_TEMPLATE` (not retryable) before any file or directory is touched. The id is never used in a path.
3. After `MOCK_CAD_DELAY_SECONDS` the PDF is built inside a per-job temporary directory (`tempfile`), read back and the directory is removed. The page lists product code, template id and version, every parameter name, value, unit and Inventor name, the job id, the quotation id and the banner `MOCK, NOT A TECHNICAL DRAWING`. The font shrinks if there are very many parameters, so the PDF always has one page. Non-printable characters in values are replaced by spaces.
4. The result carries `pdf.size_bytes`, `pdf.sha256`, `page_count`, timestamps (UTC, trailing `Z`) and `metadata.worker_id` / `worker_version`, and is validated against `cad-result.schema.json` before it is uploaded.

### Failure modes (`MOCK_CAD_FAIL_MODE`)

| Value | Result |
|---|---|
| `none` | Success with a PDF |
| `retryable` | `TIMEOUT`, `retryable: true` (the backend requeues with backoff, three attempts, then the quotation fails) |
| `permanent` | `INVALID_GEOMETRY`, `retryable: false` (the quotation fails with `CAD_INVALID_GEOMETRY`) |
| `random:<p>` | A retryable `TIMEOUT` failure with probability `p` (0 to 1), else success |
| `slow` | Waits 120 s instead of the configured delay, then succeeds. Heartbeats keep the job lock alive meanwhile |

An unknown template wins over every failure mode. Other categories (`MODEL_REBUILD_FAILED` and so on) are reserved for the real executor.

### Idempotency

A bounded in-memory cache (128 entries, oldest evicted first) maps `idempotency_key` to the successful outcome. A second execution with the same key, for the same job id, returns the same result document and the same PDF bytes without rendering again. **The cache is per process**: after a restart the same key renders a new PDF, which the backend accepts only if the hash matches, otherwise it answers 409 `CAD_RESULT_CONFLICT` (the PDF is deterministic for the same job, so in practice the hash is equal). Failures are not cached, so that a job requeued after a retryable failure gets a real new attempt. On the backend side, results are idempotent per job (`DUPLICATE`).

## Main loop behavior

- Claim, execute, upload, then claim again at once. After a 204 wait `POLL_INTERVAL_SECONDS`.
- Connection errors, 5xx and 429 on the claim: wait 1, 2, 4, 8, 16 s and then 30 s (cap), reset after a successful claim.
- 401 on any call: fatal configuration error, exit code 3.
- Result upload: up to 5 attempts on connection errors, 5xx and 429 (1, 2, 4, 8 s apart). A repeated identical result is harmless on the backend. A 4xx (for example 409 `CAD_RESULT_CONFLICT`, 422, 413) is logged and not retried. If every attempt fails the job is left as it is, and the backend requeues it when its lock times out.
- A heartbeat thread calls `POST .../jobs/{id}/heartbeat` every `HEARTBEAT_INTERVAL_SECONDS` while the job executes and uploads. A 409 `CAD_LOCK_NOT_HELD` stops it with a warning. Heartbeat errors never fail the job.
- If the executor raises, the worker uploads an `INTERNAL` failure with `retryable: true` and a fixed message.
- Logging: job id and quotation id only. Parameter values and the credential are never logged.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Clean shutdown after SIGTERM or SIGINT |
| 1 | Unexpected crash outside the job loop |
| 2 | Invalid or missing configuration (including `WORKER_MODE` other than `mock`) |
| 3 | The backend rejected the credential (401) |

## Plugging in the real executor (task C2)

Implement `mock_worker.executor.Executor` (`execute(job: CadJob) -> ExecutionOutcome`) and construct it in `main.build_worker` instead of `MockExecutor`. Everything else (contract validation, claim, heartbeat, upload, retries, shutdown) stays. Rules for implementations: resolve `template_id` only through configuration, work in a per-job temporary directory and remove it, return failures as contract results (with the error categories) instead of raising, and keep messages free of paths and licence data. Machine paths come from configuration (`INVENTOR_TEMPLATE_DIRECTORY`, `INVENTOR_WORK_DIRECTORY` in the platform env example). No Inventor or COM code belongs in this task.

## Development

```bash
uv sync
uv lock --check
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

Tests use `httpx.MockTransport` as the fake backend. `tests/data/examples.json` is a copy of the platform's contract examples. When the contract changes, copy the schemas and examples again and update `src/mock_worker/contract/schemas/SOURCE.md`.

### Integration test

`tests/test_integration.py` (marker `integration`) runs `python -m mock_worker` against a real backend. It is skipped unless `CAD_INTEGRATION_BASE_URL` is set. It registers a user, creates an `INTERIOR_STUDY` quotation (`table_width` 1200, destination country `CO`), waits for `GENERATING_CAD`, runs the worker, and checks that the quotation reaches `SENDING_EMAIL` (no email worker is running) and, with a database URL, that the CAD job `SUCCEEDED` and a `SEND_QUOTATION_EMAIL` job exists. A second test runs `MOCK_CAD_FAIL_MODE=permanent` and expects the quotation `FAILED` with `CAD_INVALID_GEOMETRY`.

Backend side (a copy of the backend `main`, PostgreSQL 16, `APP_ENV=development`):

```bash
docker run -d --name cad_it_pg -e POSTGRES_USER=app -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=app -p 127.0.0.1:55611:5432 postgres:16
# in the backend: set the variables of its .env.example (DATABASE_URL=postgresql+psycopg://app:pw@127.0.0.1:55611/app,
# CAD_WORKER_API_KEY=<key>, CAD_TEMP_DIRECTORY=<writable dir>), then
uv sync && uv run alembic upgrade head && uv run python -m scripts.seed
uv run uvicorn --factory app.main:create_app --port 18611 &
uv run python -m app.workers.quotation_worker &
```

Test side (this repository):

```bash
CAD_INTEGRATION_BASE_URL=http://127.0.0.1:18611/api/v1 \
CAD_WORKER_API_KEY=<key> \
CAD_INTEGRATION_DATABASE_URL=postgresql://app:pw@127.0.0.1:55611/app \
uv run pytest -m integration -v
```

Registration is rate limited to 5 per hour per IP: restart the backend (the limiter is in memory) after a few runs.
