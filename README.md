# CounterFact

CounterFact is a vision-language model evaluation tool for bar charts. It generates controlled chart pairs, computes the correct answers from the source data, and reduces repeatable model failures to smaller cases you can inspect and replay.

[See the result](#threshold-failure-minimization) · [Replay the demo](#quick-start) · [How it works](#how-it-works) · [Project guide](docs/guide.md)

## Threshold failure minimization

CounterFact reduced a chart that Gemma 4 31B misread from **17 bars to 3**.

| Original chart · 17 bars | Reduced chart · 3 bars |
| --- | --- |
| ![Original threshold chart with 17 bars](docs/images/threshold-before.png) | ![Reduced threshold chart containing Group J, Group P, and Group Q](docs/images/threshold-three-categories.png) |

The question was whether Group J was strictly greater than **1050.4**. Its value was **1040** in both charts, so the correct answer was **no**. Gemma answered **yes** on all three original observations and all three fresh observations of the reduced chart.

In the six-family pilot, Gemma answered **33 of 36** observations correctly. Five pairs passed on both charts. The remaining threshold pair exposed the failure above. [Benchmark details](docs/guide.md#observed-results) · [Recorded evidence](docs/threshold-regression.json)

## MSRIT chart benchmark

**Gemma 4 31B answered 45/45 synthetic chart questions correctly**, scoring 15/15 at each difficulty level. The test used one scored reply per chart across 18 highest-bar questions, 10 value lookups, and 17 threshold comparisons. One missing PNG was regenerated from the pack’s seed. The generator reproduced all 44 supplied images pixel for pixel.

Completing the run took **133 API attempts**. There were 88 server errors before all 45 replies were collected. CounterFact and the pack’s scorer agreed on every answer. [Per-chart answers, raw replies, and attempt counts](docs/msrit-gemma-results.json)

## Quick start

### Replay the demo offline

From the repository root, create a virtual environment with Python 3.11 or newer:

```sh
python -m venv .venv
```

Activate it with `./.venv/Scripts/Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash or Zsh. Then install and replay:

```sh
python -m pip install -e ".[dev]"
python -m counterfact.replay docs/threshold-regression.json
```

Look for `failure_preserved: true`. Replay checks the saved image hashes, recomputes the expected answer, and scores the archived responses. It requires no API key, database, or network calls.

### Run a live evaluation

The dashboard starts with one chart family. Add your Google AI Studio key to a local `.env` and choose **Start run**. After an interrupted request, **Retry missing observations** starts a new run and reuses matching replies. During a provider outage, **Open recorded demo** displays the verified 17-bar and 3-bar charts with their archived scores using the local backend. [Dashboard setup guide](docs/guide.md#dashboard-and-live-evaluation)

## How it works

![Architecture diagram showing the dashboard and command line sharing the evaluation engine, Gemma API, and SQLite evidence store](docs/images/architecture.png)

1. **Generate a pair.** Change a bar value or reorder categories, then compute the answer for each chart. The suite covers largest-category, value-lookup, and threshold questions.
2. **Check each chart.** Score three model responses against the expected answer. Two correct responses produce a pass. Two incorrect responses produce a fail. Provider errors and invalid output are tracked separately.
3. **Reduce a failure.** Remove bars while preserving the question and a valid chart pair. Recheck the smaller chart, then request fresh responses to confirm that the failure persists.
4. **Keep the evidence.** Store observations and run history in SQLite. Resume from cached responses, download a regression, or replay the bundled recording offline.

The dashboard’s **Threshold study** compares direct answers, chart labels, and cutoff markers with a two-step method that reads the value and applies the cutoff in Python. [Threshold study and live results](docs/guide.md#threshold-reading-study)

## Project guide

| Topic | Details |
| --- | --- |
| [Dashboard and live evaluation](docs/guide.md#dashboard-and-live-evaluation) | Local setup, credentials, and the live run workflow |
| [Scoring and minimization](docs/guide.md#chart-pairs-and-scoring) | Cache behavior, verdicts, and reduction diagrams |
| [Commands and API](docs/guide.md#commands-and-api) | CLI examples, endpoints, and environment settings |
| [Testing and project layout](docs/guide.md#testing-and-project-layout) | Test commands, CI workflow, and repository structure |

## License and attribution

CounterFact is distributed under the [Apache License 2.0](LICENSE). The [NOTICE](NOTICE) identifies the adapted Chartographer JSONL export helpers. The evaluation uses CounterFact's own synthetic charts.
