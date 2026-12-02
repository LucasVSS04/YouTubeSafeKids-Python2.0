# Evidence Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an opt-in, development-protected export of the exact data produced by a search request, so a TCC capture can be tied to an evidence JSON.

**Architecture:** A new `evidence_exporter` service will receive the original candidates and already processed/ordered videos; it will build, validate, sanitize and atomically persist a JSON. The existing search endpoint will call it only after normal processing when both the request flag and the server setting allow it. The browser will expose the diagnostic opt-in and show only the returned export ID/status.

**Tech Stack:** Python 3, FastAPI, Pydantic Settings, standard-library JSON/filesystem APIs, unittest, existing vanilla JavaScript and Jinja templates.

**Spec:** `docs/superpowers/specs/2026-10-14-evidence-export-design.md`

## Global Constraints

- Preserve the existing working-tree changes; do not reset, checkout, stage, commit or push them.
- Do not modify BERTimbau checkpoint, inference parameters, sentence selection, score calculation, or ordering logic.
- `export_evidence` defaults to `false`; `EVIDENCE_EXPORT_ENABLED` defaults to `false`, and enabled exports require `EVIDENCE_EXPORT_ACCESS_TOKEN` through `X-Evidence-Export-Token`.
- Export only data already produced by the same request; the exporter must not call a video source, filter manager or classifier.
- Save to ignored `artifacts/evidence_exports/` by default; use atomic publication and preserve normal search output if export fails.
- Exclude credentials and internal paths from all exported/public response fields.
- Tests must be offline and must not load a real model or call YouTube.

## Review Focus

- A malformed individual result or inconsistent global score must reject the export without changing the search result; Task 1 tests this.
- A request for export while the feature is disabled or lacks the configured token must not write a file or reveal internal configuration; Task 2 tests this.
- A filesystem failure after temporary-file creation must leave no published JSON and must preserve `videos`/`total`; Task 1 and Task 2 test this.
- A valid zero score must remain `0.0`, whereas unavailable analysis remains `null`; Task 1 tests this.
- The browser must show an export ID only for a successful requested diagnostic export, never for normal searches; Task 3 tests this.

---

### Task 1: Evidence exporter and configuration

**Files:**
- Create: `app/services/evidence_exporter.py`
- Modify: `app/core/config.py`
- Modify: `app/filters/educational.py`
- Modify: `.gitignore`
- Create: `tests/test_evidence_exporter.py`

**Interfaces:**
- Consumes: `candidates: Sequence[Mapping[str, Any]]`, `processed_videos: Sequence[Mapping[str, Any]]`, `query: str`, `sampling_strategy: str`, and optional model provenance already available from the loaded filter.
- Produces: `EvidenceExportResult(execution_id: str, filename: str)` through `EvidenceExporter.export(...)`.
- Raises: `EvidenceExportError` for invalid document construction or write failure; callers retain normal search data.

- [ ] **Step 1: Write failing service tests**

Create fixtures containing two processed videos (one `status: ok`, one unavailable), valid regional/individual scores and nested sensitive keys. Add tests for JSON schema fields, unchanged numeric precision, candidate/filtered order, canonical URL, `null` unavailable scores, credential removal, score mismatch rejection and atomic-write failure.

- [ ] **Step 2: Run the focused tests to verify failure**

Run: `python -m unittest tests.test_evidence_exporter -v`\
Expected: FAIL because the exporter module and configuration do not exist.

- [ ] **Step 3: Add disabled-by-default configuration and ignored storage**

Add `EVIDENCE_EXPORT_ENABLED: bool = False`, `EVIDENCE_EXPORT_DIR: str = "artifacts/evidence_exports"` and optional `EVIDENCE_EXPORT_ACCESS_TOKEN` to `Settings`. Append only `artifacts/evidence_exports/` to `.gitignore`, preserving its current entries. Add an `EducationalFilter` accessor that returns sanitized checkpoint metadata only if its classifier was already instantiated; it must not invoke `_get_classifier` or load the model.

- [ ] **Step 4: Implement `EvidenceExporter`**

Implement a focused class with `export(query, candidates, processed_videos, sampling_strategy, model) -> EvidenceExportResult`. Build the schema described by the spec; record `created_at_utc` in UTC and use UUID4 for `execution_id`. Validate finite numeric values, individual-result counts, regional arithmetic means and the equal-weight mean of available regions with `math.isclose(..., rel_tol=1e-9, abs_tol=1e-12)`. Recursively remove sensitive-key values, serialize without rounding, write to a same-directory temporary file, `flush`/`fsync`, then publish with `Path.replace`; remove the temporary file on any exception.

- [ ] **Step 5: Run the focused tests to verify success**

Run: `python -m unittest tests.test_evidence_exporter -v`\
Expected: PASS with no network access and no real model load.

### Task 2: Optional endpoint integration with failure isolation

**Files:**
- Modify: `app/api/endpoints/videos.py`
- Modify: `tests/test_backend_initialization.py` or create `tests/test_evidence_export_endpoint.py`

**Interfaces:**
- Consumes: the existing `search_videos` inputs plus `export_evidence: bool = Query(False)`.
- Produces: the existing `{videos, total}` response unchanged unless the optional export is requested; then adds `evidence_export` with public `status`, `execution_id` and `filename` fields.
- Uses: `EvidenceExporter` from Task 1 and `settings.EVIDENCE_EXPORT_ENABLED`.

- [ ] **Step 1: Write failing endpoint tests with simulated dependencies**

Add async tests proving: normal search returns the current shape and does not instantiate/export; an enabled diagnostic request with the correct token writes one evidence document whose two orders match the simulated source and sorted output; disabled or unauthorized request returns normal videos and no file; exporter exception returns normal videos/total plus `status == "failed"` and no exception details.

- [ ] **Step 2: Run endpoint tests to verify failure**

Run: `python -m unittest tests.test_evidence_export_endpoint -v`\
Expected: FAIL because `export_evidence` and the conditional integration are absent.

- [ ] **Step 3: Integrate without changing search semantics**

Capture candidate order immediately after `video_source.search_videos`; retain the existing processing loop and `processed_videos.sort(key=_video_sort_key, reverse=True)` unchanged. Only after sorting, conditionally call `EvidenceExporter` when the feature is enabled and `X-Evidence-Export-Token` matches the configured token. For disabled, unauthorized or failed export, append only a generic public diagnostic object while returning the original results. Do not move, duplicate or re-run filtering/classification.

- [ ] **Step 4: Run endpoint tests to verify success**

Run: `python -m unittest tests.test_evidence_export_endpoint -v`\
Expected: PASS; tests use only fake sources/classifiers and temporary directories.

### Task 3: Development-only interface and export ID display

**Files:**
- Modify: `app/main.py`
- Modify: `app/templates/index.html`
- Modify: `app/static/js/main.js`
- Modify: `tests/test_frontend_rendering.py`

**Interfaces:**
- Consumes: template context `evidence_export_enabled` and search response `evidence_export`.
- Produces: checkbox `#export-evidence-toggle` only in enabled environment and read-only status element `#evidence-export-status` after a search.
- Uses: `defaultRequestVideos(query, weights, exportEvidence, fetchImpl)` and `SearchManager` to send the optional parameter and display public status.

- [ ] **Step 1: Write failing rendering/unit tests**

Add tests that the home template omits diagnostic controls when the setting is false and includes an unchecked opt-in control plus status container when true. Add JavaScript-facing tests or source-level assertions that `export_evidence` is sent only when the toggle is selected and a returned `execution_id` is rendered as text, not HTML.

- [ ] **Step 2: Run frontend tests to verify failure**

Run: `python -m unittest tests.test_frontend_rendering -v`\
Expected: FAIL because diagnostic template context/control/status handling is absent.

- [ ] **Step 3: Implement the development-only diagnostic UI**

Pass `settings.EVIDENCE_EXPORT_ENABLED` to the home template. Render a clearly labelled, unchecked diagnostic checkbox, local token field and results-area live status container only under that context. Extend `defaultRequestVideos` and `SearchManager.performSearch` to send `export_evidence=true` and `X-Evidence-Export-Token` only when checked. Display `execution_id` and filename for `created`; display generic status for `disabled`/`unauthorized`/`failed`; clear status on normal searches. Use `textContent` for all returned values and do not display file paths or internal errors.

- [ ] **Step 4: Run frontend tests to verify success**

Run: `python -m unittest tests.test_frontend_rendering -v`\
Expected: PASS without loading a model or calling YouTube.

### Task 4: Full offline regression and handoff verification

**Files:**
- Modify only files from Tasks 1–3 if test findings require the minimal correction.

**Interfaces:**
- Consumes: the completed exporter, optional endpoint and UI.
- Produces: verified offline behavior and documented activation instructions; no evidence generated from external services during this task.

- [ ] **Step 1: Run focused exporter, endpoint, filter/scoring and frontend suites**

Run: `python -m unittest tests.test_evidence_exporter tests.test_evidence_export_endpoint tests.test_educational_filter_integration tests.test_educational_video_scoring tests.test_frontend_rendering -v`\
Expected: PASS; no network access, model training or external query.

- [ ] **Step 2: Run the full offline test suite**

Run: `python -m unittest discover -s tests -v`\
Expected: PASS; if tests that intentionally require optional external credentials exist, report their actual result rather than retrying services.

- [ ] **Step 3: Inspect generated test export and public response fields**

Verify one JSON with `json.load`, confirm no sensitive-key names/values, both order arrays, null unavailable scores, raw numeric values and matching ID in public `evidence_export`. Verify the normal-search test wrote no JSON.

- [ ] **Step 4: Report activation and capture association**

Document: set `EVIDENCE_EXPORT_ENABLED=true`; start the local development server; select the diagnostic control; search once; record the displayed `evidence_export_id` in the capture filename/annotation; locate `<id>.json` under `artifacts/evidence_exports/` or configured `EVIDENCE_EXPORT_DIR`. State that a disabled or failed export does not invalidate the displayed search but does not create evidence for a TCC case.
