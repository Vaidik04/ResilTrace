# Contributing to ResilTrace

Thanks for helping make Android failure and recovery testing easier to reproduce.

## How the Project Is Organized

- `resiltrace/` — Python host orchestration CLI, scenario engine, device manager, fault labs, verification adapters, evidence collector, and HTML/JSON reporting.
- `android/probe-sdk/` — Debug-only Kotlin probe library for verifying Room / outbox / app state over ADB.
- `sample-app/` — Offline Notes Android app + local FastAPI backend fixture used to demonstrate real sync and recovery failures.
- `scenarios/` — Reusable YAML reliability scenarios.
- `tests/` — Fast unit tests (no device required) and optional live-emulator integration tests.

## Local Development Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
ruff check resiltrace tests sample-app/backend-fixture
mypy resiltrace
```

## Engineering Rules We Try Not to Break

1. **Always clean up device state.** Every fault controller must snapshot baseline device state in `prepare()`, push its restore callback onto `CleanupStack`, and verify restoration afterwards.
2. **Never silently pass unsupported hardware.** If a connected phone or older API level cannot run a requested fault (for instance, emulator network shaping on a physical device), return `UNSUPPORTED` instead of pretending the step ran.
3. **Keep probes debug-only.** Application probes belong in `debugImplementation` / `androidTestImplementation` and must refuse to execute when `FLAG_DEBUGGABLE` is unset.
4. **Separate observations from verified assertions.** UI text checks are `OBSERVED`; database, outbox, system, and backend fixture checks are `VERIFIED`.

## Commit Style

Keep commits small and focused on one logical piece (a single fault module, adapter, or bug fix). Write commit subjects in the imperative mood (`add emulator console network controller`) and briefly note *why* in the body when a design choice isn't obvious.
