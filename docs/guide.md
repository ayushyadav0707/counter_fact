# CounterFact project guide

Use the [quick start](../README.md#quick-start) to install the Python project and replay the archived example. This guide covers the live dashboard, evaluation rules, commands, and configuration.

[Dashboard](#dashboard-and-live-evaluation) · [Scoring](#chart-pairs-and-scoring) · [Minimization](#failure-minimization) · [Commands and API](#commands-and-api) · [Testing](#testing-and-project-layout)

## Dashboard and live evaluation

### Start the dashboard

Start the FastAPI backend from the repository root:

```bash
python -m uvicorn counterfact.api:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal, start the React dashboard. The locked frontend requires Node.js 20.19 or later in the 20.x series, or Node.js 22.12 or later.

```bash
cd frontend
npm ci
npm run dev
```

Open [the dashboard](http://127.0.0.1:5173). Vite proxies API calls to FastAPI. The dashboard can open saved runs without credentials. A new database starts with an empty run history. The bundled recording is available through the offline command above.

### Run a live evaluation

1. Copy `.env.example` to `.env` in the repository root and add your [Google AI Studio API key](https://aistudio.google.com/apikey) as `GEMMA_API_KEY`. Git ignores the local `.env`.
2. Generate the input suite and send one chart to verify the provider connection:

   ```bash
   python scripts/generate_suite.py
   python scripts/preflight.py
   ```

   Preflight exits successfully when the provider returns a response. Read its parsed score to check whether the answer was correct.
3. Start or restart the backend so it reads the local configuration. In the dashboard, select `hard_v1` and the `gemma` profile. Set the family limit to six for a small pilot covering every question type. Enable **Fresh acquisition** to request new observations.
4. Open a case to view its charts, expected answers, and raw model responses. Select **Minimize failure** on an eligible check. After fresh confirmation, save and download its regression JSON.

Use the same suite and settings with **Fresh acquisition** disabled to resume an incomplete evaluation. CounterFact reuses matching responses and requests the missing observations.

## Chart pairs and scoring

A **family** contains an original chart, a transformed chart, and one question. CounterFact changes a bar value or reorders categories, then computes the answer independently for each chart. This makes it possible to check whether a model correctly changes its answer or preserves it when the chart changes.

| Question | Expected answer |
|---|---|
| Which category has the largest value? | The label of the unique largest bar. |
| What is the value of a named category? | The value printed on the chart. |
| Is a named category strictly above a threshold? | Yes or no. Equality returns no. |

The provider receives the chart image and question. The scorer compares the reply with the reference answer computed from the chart data. It accepts a JSON object with exactly one `answer` key, optionally wrapped in a code fence. The current scorer rejects arrays and objects inside that key. Category labels are compared case-insensitively, numbers use a small tolerance, and threshold answers accept booleans or yes and no. Offline replay uses the scorer version recorded in its archive.

![Scoring workflow from chart validation and cached or fresh observations through the three-response vote and saved evidence](images/scoring-workflow.png)

A chart **passes** with at least two correct responses and **fails** with at least two incorrect responses. A complete group without either majority is **mixed**. An incomplete group is **inconclusive**. Invalid output stays separate from wrong answers. Provider errors leave missing observations, and every outbound attempt, including a retry, counts against the job's budget.

The cache key uses the image bytes, question, provider, model, and generation settings. Saved checks point to their actual observation IDs so a later acquisition does not rewrite the evidence of an earlier run.

## Failure minimization

![Minimization workflow showing candidate removal, validity checks, and fresh confirmation before saving a regression](images/minimization-workflow.png)

The minimizer removes bars from both sides of the pair while preserving the question's target and the validity of the transformation. It tests a **wrong-answer** failure on one chart or a **correct-to-incorrect** failure across the original and transformed charts. It reserves attempts for a fresh check of the best candidate. The resulting size reflects the search and its budget.

## Observed results

The six-family pilot used Google's `gemma-4-31b-it` model with scorer version 2, temperature 0, minimal thinking, and a 1,024-token output cap. It produced **33 correct and 3 incorrect responses across 36 observations**. Five pairs passed on both charts. The remaining threshold pair passed on the transformed chart and failed on the original. Intermittent HTTP 503s required resumption. Those provider errors are counted separately from scored responses.

The completed check on the three-category candidate also recorded three incorrect responses before fresh confirmation.

## Offline replay

Run `python -m counterfact.replay docs/threshold-regression.json` from the repository root. Replay uses the scorer version stored in the recording.

| Exit code | Meaning |
|---|---|
| `0` | The archived responses reproduce the failure on both charts. |
| `1` | The archived responses do not reproduce the failure on both charts. |
| `2` | The recording could not be read or verified. |

## Commands and API

| Command from the repository root | Purpose |
|---|---|
| `python -m counterfact tests/fixtures/bar_pair.json` | Render a chart pair and print its manifest and expected answers. |
| `python scripts/generate_suite.py` | Generate the built-in synthetic suite and images. |
| `python scripts/preflight.py` | Verify the configured provider with one chart. |
| `python scripts/pilot.py --limit 6 --cap 42 --fresh` | Run a six-family live pilot with a bounded attempt budget. |
| `python scripts/minimize_real.py` | Minimize an eligible failure from stored evidence using the configured model. |
| `python scripts/rescore.py` | Rescore saved observations and check snapshots from SQLite offline. |
| `python -m counterfact.replay docs/threshold-regression.json` | Verify and replay the portable recording offline. |

Omit `--fresh` to resume a pilot from the cache. Use `--continue-on-provider-error` to continue to later charts after a transient failure exhausts its retries. A persistent rate limit, authentication error, or exhausted budget can stop the run with partial evidence saved.

The backend serves a [local OpenAPI reference](http://127.0.0.1:8000/docs). The main endpoints cover:

| API | Purpose |
|---|---|
| `GET /api/health`, `/api/models`, `/api/suites` | Check storage and see the configured profile and available suite. |
| `GET /api/runs`, `POST /api/runs` | List saved runs or enqueue a new run. |
| `GET /api/runs/{id}`, `GET /api/runs/{id}/cases/{case_id}` | Poll a run or inspect a case and its observations. |
| `POST /api/minimizations`, `GET /api/minimizations/{id}` | Queue a reduction and inspect progress and confirmation. |
| `POST /api/runs/{id}/cancel`, `POST /api/minimizations/{id}/cancel` | Request cancellation and keep the evidence acquired so far. |
| `POST /api/regressions`, `GET /api/artifacts/{hash}` | Retrieve a confirmed regression and serve a stored chart. |

## Configuration

Values come from environment variables or the ignored local `.env` file. The [template](../.env.example) lists the supported settings.

| Setting | Purpose |
|---|---|
| `GEMMA_API_KEY` | Backend credential for live requests. |
| `GEMMA_BASE_URL`, `GEMMA_MODEL_ID` | OpenAI-compatible endpoint and model. The defaults target Google Gemma 4 31B. |
| `INFERENCE_TIMEOUT_SECONDS`, `MAX_RETRIES` | Per-request timeout and bounded retry count. |
| `GEMMA_CONFIG_REVISION` | Change this to separate the cache after changing the provider configuration. |
| `COUNTERFACT_DATA_DIR` | Location for the SQLite database, charts, suites, and regressions. Defaults to `data/`. |

The dashboard is intended for local use. The backend accepts jobs with the credential configured on the machine, so keep it bound to loopback when running the documented setup.

## Testing and project layout

From the repository root:

```bash
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m pytest
cd frontend
npm ci
npm run build
```

The automated tests cover chart validity, rendering, scoring, cache resumption, attempt limits, cancellation, regression confirmation, API responses, and offline replay. They use test adapters for network paths. The [CI workflow](../.github/workflows/checks.yml) runs the Python checks and offline replay on Windows and Ubuntu and builds the frontend on Ubuntu.

```text
counterfact/   Evaluation engine, storage, replay, and FastAPI
frontend/      React dashboard and Vite proxy
scripts/       Suite generation, preflight, pilot, and offline rescoring
docs/          Recorded threshold failure and the chart images
tests/         Automated checks and synthetic fixtures
data/          Generated local database and artifacts, ignored by Git
```
