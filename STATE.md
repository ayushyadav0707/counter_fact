# Current State

- The local module command renders chart pairs and prints their manifests. The FastAPI and React workflow supports the built-in suite, saved run evidence, failure minimization, and regression JSON downloads.
- The worker releases in-memory job state at completion or cancellation and retains attempt counts in SQLite. The dashboard refreshes run history when job status changes and refreshes evidence when progress changes.
- Scorer version 3 classifies array and object answers as `invalid_output`. It also handles deeply nested malformed replies. Cached raw responses use the current scorer when reused. The portable recording replays with its original scorer version 2.
- Live preflight passed with Gemma 4 31B on the Google endpoint. All 36 observations in the six-family pilot completed across 104 outbound attempts. Five pairs passed on both charts. One threshold pair was mixed because all three answers on the original chart were incorrect. The README records the per-family results and completed run ID.
- The suite generator and preflight share the configured data directory. Regression exports identify their source run, case, and scorer version. The pilot can continue after transient provider errors while preserving incomplete results.
- The portfolio recording contains six live Gemma replies and the original and reduced PNGs. Offline replay verifies both image hashes and reproduces the 17-to-3-category failure without credentials, network access, or SQLite.
- The threshold study compares direct answers, label and marker variants, and exact-value extraction followed by comparison in Python. The live regression comparison improved from 3 of 6 correct archived direct answers to 6 of 6 correct with extraction and comparison. On new boundary charts, extraction was exact on all eight acquired responses. Provider errors left one planned extraction response missing.
- Threshold studies run from the dashboard or CLI. The challenge set adds nine seeded cases across three levels of precision. Each study can resume its missing slots, and its matched accuracy uses only charts where every selected method returned all three responses.
- A fresh four-method Gemma comparison completed on the `decimal-below` challenge chart after resumption. Each method scored 3 of 3, and the extraction method read all three values exactly. The guide records the result and its coverage.

## Local verification

Verified on Windows with Python 3.14 and Node.js 24. The Python suite passed all 179 tests with one Starlette/AnyIO deprecation warning. Ruff lint and format checks, `pip check`, and the frontend production build passed. Offline replay reproduced the recorded threshold failure. The local chart-pair command returned `Lab B` for the original chart and `Lab A` for the transformed chart.

A fresh local backend and Vite server also passed an HTTP smoke check. The frontend shell loaded, the proxy reached the backend, and the API listed the built-in 20-family suite.

A browser smoke test with an isolated test adapter verified run creation, cache replay, chart display, reopening an active minimization, regression download, and mobile layout. All three README diagrams rendered successfully.

A mobile browser smoke test with an isolated test adapter verified that the dashboard starts a threshold study, restores it after reload, and resumes only its five missing responses.

An end-to-end test with simulated provider responses completed all 108 observations across the nine seeded challenge charts and four methods. Resuming that completed study from the CLI code path made zero provider calls.
