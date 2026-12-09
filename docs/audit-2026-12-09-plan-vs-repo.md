# Audit — Repository vs PLAN.md (2026-12-09)

**Issue:** #1 — Audit repository against PLAN.md and list gaps
**Milestone:** PLAN.md Next Iteration: Import-to-Board Vertical Slice
**Audited commit:** `e9a528297309f0abb9e0eed697852e96820b8967` (branch `main`, origin `github.com/jacobrenn/AIProjectApp`)
**Auditor role:** read-only inspection plus backend check execution; **no application code was changed by this audit** (this document is the only addition).
**Companion:** feeds issue #2 (PLAN.md scope drafting), issue #3 (test strategy / traceability matrix), and issues #4–#14.

## 1. Method

The audit combined (a) direct file inspection with `file:line` citations, (b) executing the documented backend checks, and (c) explicit marking of anything that could not be executed in this environment. Frontend checks and the Playwright suite were **not run** (no `node`/`npm` in this environment); those claims are marked *verified by inspection only* or *unverifiable* rather than asserted.

Environment notes:

- `uv` 0.13.13 present; `uv sync` succeeded with `UV_CACHE_DIR=/work/.uv-cache` because the default cache location (`/data/pyagent`) is a 64 MB tmpfs that filled up (`No space left on device`). The lockfile resolved normally once the cache was relocated; this is an environment constraint, not a repo defect.
- A `uv`-managed `.venv` was created inside `apps/api/` during verification; it is covered by `.gitignore` (`.venv/`) and is not part of this change.
- `node`/`npm` are not installed here, so `npm run typecheck`, `npm run build`, and `npm run test:e2e` were not executed. All frontend statements below are code inspection only.
- `docker` was not used; claims requiring a running stack are marked as such.

### Commands executed and raw results (at `e9a5282`)

| Command | Result |
|---|---|
| `cd apps/api && uv sync` | OK (after cache relocation) |
| `uv run pytest --collect-only -q` | `92 tests collected in 0.46s` |
| `uv run pytest -q` | `91 passed, 1 skipped, 1 warning in 5.55s` (skip: `tests/test_postgres_integration.py` — `TEST_DATABASE_URL` not set) |
| `uv run pytest -rs -q` | confirms the skip: `SKIPPED [1] tests/test_postgres_integration.py:48: Set TEST_DATABASE_URL to a disposable PostgreSQL database` |
| `uv run ruff check control_center tests alembic` | `All checks passed!` |
| `uv run ruff format --check control_center tests alembic` | **FAILS (exit 1): `36 files would be reformatted, 51 files already formatted`** (ruff 0.17.6, per `uv.lock`) |
| `grep -c "def test_" apps/api/tests` | 74 test functions (parametrization expands them to 92 collected) |
| `ls .github` | `No such file or directory` |
| `ls .python-version .nvmrc .tool-versions` | none exist |
| Frontend / Playwright / `npm audit` | **not run** — node/npm unavailable in this environment |

## 2. Executive summary

The repository is in genuinely good shape relative to PLAN.md's "Done" claims for the two existing vertical slices: the backend suite passes (91 passed / 1 skipped), lint passes, the domain model, boards, proposals/approvals, and experiment machinery all exist and are exercised by tests. However, the active milestone — **Import-to-Board** — has **zero implementation** in the repo: no importer, no parser, no import API route, no import UI, no CI, no pinned runtimes. PLAN.md does not mention this milestone anywhere; its §10 (Recommended next steps) and §15 (Definition of the next milestone) still describe the experiment-suite phase. The gap list below is therefore mostly *missing-functionality* gaps, plus a small number of documented-contradiction findings. No PLAN.md section currently covers the import-to-board slice, so per the deliverable's acceptance criteria, issues #2–#14 mostly map to explicitly marked gaps rather than to existing PLAN.md sections.

## 3. Gap list

Status legend: **Missing** (nothing exists), **Partial** (scaffolding exists, insufficient), **Contradicted** (docs/claims disagree with reality), **Unverifiable** (cannot be checked here).

| ID | Area | PLAN.md / milestone expectation | Evidence (path:line) | Status | Blocks |
|---|---|---|---|---|---|
| G-01 | CI | Deliverable d2 requires a PR CI gate that fails on lint/typecheck/test/build failure. No CI exists at all. | `ls .github` → missing; `Makefile` has `check` (`Makefile:50`) but nothing invokes it on PRs; README/CONTRIBUTING describe only local checks | Missing | #6 (d2) |
| G-02 | PLAN.md importer | Issues #7–#13 require a Markdown PLAN.md → milestones/deliverables/issues pipeline (parser, diagnostics, persistence, API, UI). Nothing exists: no import route, no import UI, no import service. | `apps/api/control_center/api/router.py:19-29` (no import router); `grep -ri "plan-next-iteration\|import-to-board"` → no hits; `apps/web` contains no paste/upload/preview/diagnostics code (inspection of `apps/web/components/project-workspace.tsx`, `apps/web/lib/api.ts`) | Missing | #7–#13 (d3, d4) |
| G-03 | Changeset caps | An importer for real PLAN.md files will exceed the planner's hard caps. | `apps/api/control_center/services/changesets.py:49-63` — max 32 ops, ≤4 milestones, ≤8 deliverables, ≤20 issues. `parse_agent_plan` (`changesets.py:144-166`) parses a JSON changeset contract, not Markdown; it is not an importer. | Partial (reuse candidate, not usable as-is) | #7, #8, #9 |
| G-04 | Toolchain pinning | d2 requires pinned/locked dependency versions and a clean-checkout setup. Locks exist (`uv.lock`, `apps/web/package-lock.json` lockfileVersion 3) but no runtime pinning: no `.python-version`, `.nvmrc`, `.tool-versions`, no `engines`/`packageManager` in `apps/web/package.json`; Dockerfiles pin by tag only (`apps/api/Dockerfile` `python:3.12-slim`, `apps/web/Dockerfile` `node:22-alpine`, `infra/pyagent/Dockerfile` `python:3.12-slim`); `compose.yaml:20` uses `rustfs/rustfs:latest` (unpinned); `compose.yaml:5` uses `postgres:17-alpine` | See evidence column | Partial | #4 (d2) |
| G-05 | Frontend lint | d2's CI gate implies lint for all code; frontend has no lint script and no ESLint config — only `typecheck` and `build` (`apps/web/package.json` scripts: `dev`, `build`, `start`, `typecheck`, `test:e2e`, `test:e2e:ui`) | `apps/web/package.json` (scripts block) | Missing | #5, #6 (d2) |
| G-06 | `.env.example` coverage | d2 requires `.env.example` to contain all required variables with placeholders and no secrets. Core vars are present, but `EXECUTOR_URL` appears only as a compose default (`compose.yaml:266`), not in `.env.example`; `S3_*`, `EXECUTOR_URL` etc. ship with working dev defaults that are substituted silently, so completeness is untested | `.env.example` (full file), `compose.yaml:86-90,248-252,266` | Partial | #4, #6 (d2) |
| G-07 | Dev-default credentials | `.env.example` ships development defaults: `SECRET_KEY=replace-with-a-long-random-value` (line 4), `POSTGRES_PASSWORD=control_center_dev_password` (line 42), `DATABASE_URL` with same password (line 43), `RUSTFS_ACCESS_KEY`/`RUSTFS_SECRET_KEY=rustfsadmin` (lines 46-47), `POSTGRES_USER=control_center`. These are placeholders, not real secrets, and are appropriate for local dev — but they are unflagged in docs and unverifiable in CI; d2's "no secrets" criterion should explicitly carve these out or replace them with generated placeholders | `.env.example:4,42-47`; `compose.yaml` defaults | Partial (accepted risk; needs explicit decision) | #4 (d2) |
| G-08 | Import persistence / idempotency | d3 requires "applying then re-reading an import preserves milestone/deliverable/issue counts and titles" and rollback on invalid input. The domain model has no import-provenance or import-idempotency fields on `Project`, `Milestone`, `Deliverable`, `Issue`, or `Artifact` (`apps/api/control_center/models.py:89-131,148-170,353+`); `WorkflowState` exists (`models.py:134-146`) and matches the six required states. Reuse of `Proposal`/`Artifact` audit trail (the only transactional-apply path, `services/proposals.py:29+` → `changesets.apply_operations`) is plausible but undecided. | See evidence column | Partial / undecided design | #7, #9 (d3) |
| G-09 | PLAN.md coverage of the iteration | PLAN.md never mentions the import-to-board milestone: §10 "Recommended next steps" (`PLAN.md:362-372`) covers only experiment-suite validation and hardening; §15 "Definition of the next milestone" (`PLAN.md:437-441`) defines the *experiment-suite* milestone; §9 Phase 6 (`PLAN.md:341`) is "In progress"; no occurrence of "import-to-board" or `plan-next-iteration` anywhere in the repo | `PLAN.md:362-372,437-441`; `grep -ri "import-to-board\|plan-next-iteration"` → no hits | Contradicted (plan vs. active milestone) | #2 (d1) |
| G-10 | Test-count claims | `PLAN.md:378` "91 backend tests" — reproducible only as *passed count* (`91 passed, 1 skipped`); `92 collected`, `74 def test_`. `PLAN.md:379` "12 Playwright browser tests" — matches 12 `test(` occurrences in `apps/web/e2e/*.spec.ts` (verified by inspection; suite not executed here). `PLAN.md:386` "`npm audit` clean at the time of writing" — unverifiable (no npm here). | `PLAN.md:378-386`; command outputs in §1 | Contradicted (stale/imprecise) | #2 (d1) |
| G-11 | Documented `ruff format --check` fails | README, CONTRIBUTING, AGENTS.md all list `uv run ruff format --check control_center tests alembic` as a required local check; on a clean checkout with the locked ruff (0.17.6) it fails: `36 files would be reformatted`. CI (when added per d2) would fail immediately. | `README.md:310`, `CONTRIBUTING.md:28`, `AGENTS.md:43`; ruff output in §1 | Contradicted | #5, #6 (d2) |
| G-12 | Frontend verification | Frontend typecheck/build and all 12 Playwright tests could not be executed in this environment (no node/npm). Playwright config and specs exist (`apps/web/e2e/`, 9 spec files); claims of browser coverage are inspection-only here. | `apps/web/e2e/*.spec.ts` (12 tests by grep), `apps/web/package.json` scripts | Unverifiable here | #5, #6, #13, #14 (d2, d4, d5) |
| G-13 | Postgres integration test skipped by default | `tests/test_postgres_integration.py` skips without `TEST_DATABASE_URL`; d2/d3 need this in CI (or documented as opt-in) to substantiate migration/persistence claims. No CI exists to set it anyway. | `apps/api/tests/test_postgres_integration.py:48`; skip line in pytest output | Partial | #6, #7, #9 (d2, d3) |
| G-14 | No sample PLAN.md fixture | d5 requires a committed sample PLAN.md fixture used by tests; none exists (`apps/web/e2e/fixtures.ts` is e2e plumbing, not a PLAN.md sample; no `fixtures/` of PLAN.md anywhere). | `find . -iname '*PLAN*.md'` → only root `PLAN.md` | Missing | #13 (d4, d5) |
| G-15 | Import API undocumented | `docs/API.md` documents proposals/artifacts but no import/preview endpoints (they do not exist); when built, API docs must gain them or docs will drift further | `docs/API.md:81-83` and full file (no import routes) | Missing (follows G-02) | #10 (d3, d4) |
| G-16 | Workflow states | d4 requires the board to show Backlog, Todo, In Progress, In Review, Done, Canceled — the seeded states match exactly | `apps/api/control_center/services/tenancy.py:14-21`; board UI exists (`apps/web/components/project-workspace.tsx`, `apps/web/lib/api.ts:756` `getBoard`) — inspection only | Confirmed present (no import path yet) | #12 (d4) |
| G-17 | Makefile/CI parity | `Makefile:1,50` exposes `test-api`, `test-web`, `lint-api`, `check`, but no `format-check` target; documentation lists format check separately from make targets — minor drift, relevant when wiring CI to make | `Makefile:1,50-52` | Partial | #5, #6 (d2) |
| G-18 | Docs for iteration absent | `docs/` contains API/OPERATIONS/SECURITY/LIVE_SUITE_VALIDATION/ADRs 0001–0012 — nothing about the import iteration; the audit itself is the first import-related doc | `ls docs` | Missing | #2, #14 (d1, d5) |

## 4. Contradictions called out separately (not silently resolved)

- **C-01 — "91 backend tests" vs. reality.** `PLAN.md:378` is reproducible only as `91 passed`; collection yields `92 tests` and `74 def test_` functions. PLAN.md does not state which metric it means. This audit reports all three; the wording in PLAN.md should be made precise in issue #2.
- **C-02 — Documented format check fails.** README/CONTRIBUTING/AGENTS instruct contributors to run `ruff format --check`, which fails on the clean tree at this SHA (36 files). Either the docs or the tree is wrong today; this must be fixed (format pass or ruff version decision) before a CI gate can be added — assigned to issues #5/#6, flagged here because it invalidates "docs are accurate" as an assumption.
- **C-03 — Milestone definition is stale.** `PLAN.md:437-441` ("Definition of the next milestone") describes the experiment-suite milestone; the actual milestone (per control center) is Import-to-Board. `PLAN.md:362-372` omits it entirely. Whether §15 is rewritten for this milestone or a new `docs/plan-next-iteration.md` carries the definition is an **open question** (Q3), not decided here.
- **C-04 — Phase 6 status vs. milestone.** `PLAN.md:341` marks Phase 6 "In progress" with live multi-job validation outstanding; the control-center milestone does not reflect this. Not an error per se — two concurrent efforts — but PLAN.md never reconciles them.
- **C-05 — "`npm audit` clean at the time of writing"** (`PLAN.md:386`) cannot be verified in this environment and has no CI evidence; treat as stale until re-run.
- **C-06 — `EXECUTOR_URL` undocumented in `.env.example`** but required by compose (`compose.yaml:266`, default `http://executor:8003` for the worker). Docs elsewhere (`docs/OPERATIONS.md`) cover it; `.env.example` alone is incomplete.
- **C-07 — ruff format drift.** The locked toolchain (ruff 0.17.6) disagrees with the committed formatting; `pyproject.toml` allows `ruff>=0.9,<1`, so a fresh `uv sync` on a newer ruff may produce *different* results than 0.17.6. Pinning a formatter version (or formatting once with the locked version) is required for a reproducible gate.

## 5. PLAN.md section-by-section mapping

| PLAN.md section | Claim/content | Status vs repo | Evidence |
|---|---|---|---|
| §1 Current implementation status (`PLAN.md:10`) | Phases 1–4 done, 5–6 in progress | Consistent with code (domain model, agents, experiments all present and tested) | `models.py`, `services/`, test suite |
| §3 Scope strategy (`PLAN.md:62`) | Vertical slices A/B | Implemented; not affected by this audit | — |
| §4 Architecture (`PLAN.md:85`) | FastAPI monolith, worker, executor, egress proxy | Consistent with tree (`apps/api`, `compose.yaml`) | compose services list |
| §5 Domain model (`PLAN.md:149`) | Lists implemented + "Not yet modeled" | Accurate; note no import-provenance fields exist (G-08) | `models.py`; `PLAN.md:181-186` |
| §8 API surface (`PLAN.md:234`) | Router groups | Accurate; **no import group exists** (G-02) | `api/router.py:19-29`; `docs/API.md` |
| §9 Delivery phases (`PLAN.md:247`) | Phase 6 "In progress" | True for suites; silent on import iteration (C-03) | `PLAN.md:341` |
| §10 Recommended next steps (`PLAN.md:362`) | Experiment-suite validation, hardening | Omits this milestone entirely (G-09) | — |
| §11 Testing and evaluation (`PLAN.md:374`) | 91 tests / 12 Playwright / npm audit | Backend counts reproducible (with C-01 caveat); frontend unverified here; audit claim unverifiable (G-10, C-05) | §1 commands |
| §12 Principal risks (`PLAN.md:396`) | Generic | Still valid; no import-specific risks listed (issue #2 should add them) | — |
| §13 Explicitly deferred (`PLAN.md:409`) | Feature de-scope list | No conflict with import slice | — |
| §14 ADRs (`PLAN.md:422`) | ADR 0001–0012 | All 12 files exist (`docs/adr/`) | `ls docs/adr` |
| §15 Definition of the next milestone (`PLAN.md:437`) | Experiment-suite milestone definition | Stale relative to the active milestone (C-03) | — |

## 6. Traceability — milestone deliverables and issues → gaps

**Deliverable d1 — Reconciled PLAN.md and iteration specification** — this audit seeds it; issues #2/#3 own the document itself. Gaps: G-09, G-10, G-18; C-01, C-03, C-04.
**d2 — Reproducible foundation and CI quality gate** — G-01, G-04, G-05, G-06, G-07, G-11, G-13, G-17, C-02, C-06, C-07.
**d3 — Domain model, parser, persistence** — G-02, G-03, G-08, G-13, G-15.
**d4 — End-to-end import-to-board slice** — G-02, G-14, G-15, G-16 (states confirmed), G-12 (verification constraints).
**d5 — Verification evidence and handoff** — G-12, G-14, G-18; requires re-running all §1 commands in a clean clone with node available.

| Issue | Title | Maps to |
|---|---|---|
| #1 | Audit repository against PLAN.md | This document |
| #2 | Draft next-iteration PLAN.md scope and non-goals | G-09, G-10, G-18, C-01, C-03, C-04; d1 |
| #3 | Define test strategy and traceability matrix | G-10, G-12, G-13; §1 baseline counts |
| #4 | Pin toolchain and document clean-checkout setup | G-04, G-06, G-07 |
| #5 | Add lint, typecheck, unit-test, and build scripts | G-05, G-11, G-17; C-02, C-07 |
| #6 | Add pull-request CI with quality gates | G-01, G-06, G-11, G-13; d2 |
| #7 | Create domain schema and migrations for plan entities | G-02, G-03, G-08 |
| #8 | Implement PLAN.md parser with diagnostics fixtures | G-02, G-03, G-14 |
| #9 | Persist import transaction with rollback | G-03, G-08, G-13 |
| #10 | Build import preview API or server action | G-02, G-15 |
| #11 | Build paste/upload import UI with preview and diagnostics | G-02, G-16 |
| #12 | Render persisted import on status board | G-16 (states confirmed), G-02 |
| #13 | Add sample PLAN.md fixture and end-to-end happy path | G-12, G-14 |
| #14 | Verify fresh clone and produce handoff evidence | All; §1 command list is the baseline |

Note on d1's acceptance criterion ("every milestone issue maps to a PLAN.md section **or an explicitly marked gap**"): with the sole exception of G-16 (board states, confirmed) and the general Phase 1–6 status claims, **every issue maps to an explicitly marked gap**, because PLAN.md contains no import-to-board section today. That is the finding, not a defect in this audit.

## 7. Open questions (for the maintainer — not decided here)

1. Should this audit remain a standalone file (`docs/audit-2026-12-09-plan-vs-repo.md`), fold into `docs/plan-next-iteration.md` (issue #2), or be superseded by the issue #2 document?
2. Should PLAN.md §15 be rewritten to define the Import-to-Board milestone, or is it intentionally retained as the experiment-suite definition (i.e., simply stale)?
3. Which test-count wording should PLAN.md adopt — collected (92), passed (91+1 skip), or `def test_` (74)?
4. Is correcting PLAN.md's test-count / `npm audit` claims in scope for issue #2, or should they be fixed immediately as part of this PR?
5. Is browser-level (Playwright) verification required evidence for d4/d5, or is backend + inspection sufficient with the browser suite marked environment-dependent?
6. Is `ruff format` drift (G-11/C-07) to be fixed by one reformat commit, by pinning an older ruff, or deferred to issues #5/#6?
7. Should `.env.example` dev-default credentials be replaced with generated placeholders now, or documented as intentional local-only defaults (d2 decision)?
8. Is the `POSTGRES_PASSWORD`/`trust` posture of `test_postgres_integration.py` acceptable for CI (service container with ephemeral credentials), or should it remain opt-in?
9. Should issue #2's new iteration spec live in `PLAN.md` itself or in `docs/plan-next-iteration.md` (avoiding further bloat of PLAN.md)?

## 8. Non-goals of this audit

- No application, test, migration, or configuration changes were made.
- PLAN.md, README.md, CONTRIBUTING.md, and AGENTS.md were read but **not edited** — their corrections belong to issues #2/#4/#5.
- No CI was added, no dependencies were bumped, no formatting was applied.
- No claims are made about runtime behavior that was not executed (see §1); browser/e2e behavior is inspection-only.
- No secrets were introduced; `.env.example` values quoted here are the committed development placeholders.

## 9. Verification of this document

Every gap above carries a `path:line` or command-output citation verifiable at `e9a5282`. Re-running §1 reproduces the backend results. The two known-soft spots are explicitly flagged rather than asserted: frontend/browser execution (unavailable here) and the `npm audit` claim (unverifiable here). A reviewer should spot-check at least G-01, G-02, G-03, G-09, G-11 against the tree before merging.
