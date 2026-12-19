# Setup and evaluation

Start with the [README](../README.md). Run these commands from the project root with the virtual environment activated. The evaluated environment used Python 3.13 and scikit-learn 1.10.0. The requirements file is not a complete package lock. The optional Windows Node.js launcher runs the same FastAPI server via `npm.cmd --prefix frontend start`.

## Restore the filings

The source checkout omits roughly 6.36 GB of original filings, model binaries, runtime caches, credentials and user data. The hosted dashboard already has the full set. For a local rebuild, obtain the public documents from the filing links in each split's `index.csv`. Put the PDFs under `data/{train,validation,test}/RHPs/` using the exact filenames in the index. Respect source access terms. Some source URLs may have moved. Use the recorded hashes to detect revisions.

```python
from pathlib import Path
import csv, hashlib
for split in ("train", "validation", "test"):
    directory = Path("data") / split
    with (directory / "index.csv").open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            path = directory / "RHPs" / row["file"]
            assert path.is_file(), path
            assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"], path
```

The training loader reads `data/processed/train_enriched.csv`. Validation and test use their own `ipo_listing_details.csv`. Preserve row order and keep listing outcomes out of the input features. See [source notes](../data/processed/README.md) for optional historical reconstruction. The processed snapshots are included. The raw archive ZIPs are separate inputs and are only needed to repeat the backfill. The subscription module can refresh archive pages using `python -m backend.subscriptions --fetch`.

## Rebuild locally

Use a separate working copy for experiments. Training overwrites generated models and metrics. Only load trusted, locally generated model files. PyMuPDF can use local Tesseract for low-text pages if installed.

```powershell
python -m backend.ingestion
python -m backend.model
python -m backend.model --daily
python -m backend.model --blend
python -m backend.model --direction
python -m backend.history
python -m evaluation.retrieval
python -m evaluation.retrieval --multi
python -m evaluation.answers --deep
python -m evaluation.chat
python -m pytest -q tests
node --check frontend/app.js
node --check frontend/results.js
```

The neural weights, daily model, blend and classifiers are written under `artifacts/models/`. The application reads generated scores from `artifacts/metrics/`. Rebuild the indexes after replacing any PDFs. Restart the server after rebuilding. The optional `python -m evaluation.benchmark` regenerates and replaces `data/gold.jsonl` using the local filing text. Preserve the checked-in bank for matched comparisons.

## Listing history

The checked-in `data/processed/listing_history.json` contains the 827 historical points. Regenerate it with `python -m backend.history` after retraining the closing blend. The builder checks the final 100 predictions against the saved evaluation. The Results tables also need the model metrics, multi-hop retrieval file, chat regression summary and complete DeepEval scores from the `grounded` run. Publish a verified run summary as `artifacts/metrics/grounded.json` if using another run name.

Keep one worker with `IPO_SCHEDULER=1` and persistent `artifacts/jobs` storage. At startup and once per hour the updater reads scheduled `.daily` snapshots, ignoring interactive jobs. It joins the symbol and offer start date to the NSE public past issues feed, then matches the EQ symbol and listing date in the NSE daily full securities file. The last eligible forecast is retained. Missing or ambiguous prices stay pending. The final issue price can differ from the forecast's upper band.

The server atomically stores new matched points in `artifacts/jobs/listed.json` and never rewrites a settled forecast. Back up the jobs volume. The public `/api/listing-history` returns only date, issuer, actual gain, forecast gain and sample or forecast date. Results reads the series on open and checks for updates every 15 minutes while visible. Tests cover mismatches, late data, repeat processing and year rollover.

## Hosted services and consent

Use private environment variables. Never commit the values. Each of `GROQ_API_KEYS`, `GOOGLE_API_KEYS`, `OPENROUTER_API_KEYS` and `NVIDIA_API_KEYS` accepts a JSON array of strings. The provider loader checks a sibling `Project-AI/.env`, the project `.env` and the file named by `IPO_ENV`, in that order. Process variables override those file values. Use `IPO_OFFLINE=1` to disable new AI provider calls. Exchange and filing lookups can still use the network.

Public filing excerpts may go to hosted providers. The upload flow requests consent for external processing. Local jobs, files, cached responses and conversation history persist on disk. A browser cookie controls job access. Clearing it does not erase server files. API keys rotate on uncached requests with per-key cooldowns. Review service quotas before running benchmarks.

## DeepEval on 200 questions

Run on an isolated copy of the public dataset with the scheduler disabled. Use a new run name for every model change. Hosted judging requires eligible provider credentials and can consume substantial quota.

```powershell
$env:IPO_SCHEDULER = "0"
$env:IPO_OFFLINE = "0"
$env:IPO_BENCHMARK = "experiment01"
python -m evaluation.cloud generate
python -m evaluation.cloud judge
python -m evaluation.cloud score
```

Generation resumes by case ID. Judging resumes missing scores and checks the fingerprint of the question, answer and evidence. Repeat the judge command if there are pending metrics. Check that each native metric has `n = 200` in the run JSON. The separate page-directed arithmetic test and four-row retrieval evaluation use different inputs. The [project report](report.md) explains the comparisons.

## Deployment

The [Dockerfile](../Dockerfile) builds the API and frontend. It excludes the dataset and runtime artifacts. [start.sh](../deploy/start.sh) describes the production layout on Linux. It expects the image `ipo-intelligence`, a populated `~/ipo`, the daywise cache directory, generated models and two private environment files. It creates containers with fixed names. Use a clean host or a managed rollout that retains a rollback image.

- `~/ipo-auth.env` provides `IPO_HOST` for Caddy. DNS must point to the host, with ports 80 and 443 available for HTTPS.
- `~/ipo-runtime.env` supplies the provider arrays, `PUBLIC_URL` including HTTPS, Neon `DATABASE_URL`, `SMTP_USER`, `SMTP_PASSWORD` and `IPO_SCHEDULER=1` for alerts. Use one scheduler worker. Local email alerts are optional.
- Verify `/api/health`, `/api/catalog`, `/api/ipos` and `/api/results`. Then check a new report, citation links, PDF download and browser isolation. Keep database records and runtime directories private.

### Private MLflow monitoring

Run `sh deploy/mlflow.sh` once on the Docker host. Set `IPO_MLFLOW_URL=http://ipo-mlflow:5000` in the private runtime file before starting the API. Omit it to disable tracking. The SQLite store lives in `~/ipo-mlflow`. Keep port 5000 private. Connect with `ssh -N -L 127.0.0.1:5050:127.0.0.1:5000 user@host` and open http://127.0.0.1:5050.

In **IPO Intelligence**, filter by `tags.environment = 'production'` to exclude verification calls. Each provider attempt, cache hit, report or question records metadata such as operation, provider, one-based key slot, outcome, latency and attempt number. The bounded queue can drop events during outages. No prompts, answers, documents or keys are sent to MLflow.

Authentication failures tagged `ACCOUNT_STATE_INVALID` isolate the credential across operations for 24 hours. Restore the account or replace that entry in the private provider array and recreate the API container. A replacement key has a new fingerprint. Rate limits and service outages have separate cooldowns per operation.
