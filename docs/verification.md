# Verification & Probes

## Why Four Verdicts?

Reliability tests shouldn't hide missing capabilities or unreachable probes behind a generic failure or a false pass:

- **`PASS`** (exit code `0`): All required assertions passed and cleanup verified.
- **`FAIL`** (exit code `1`): At least one required invariant failed or an unhandled fatal crash/ANR appeared in logcat.
- **`INCONCLUSIVE`** (exit code `3`): A probe, backend fixture, or expression failed to answer cleanly (cannot prove pass or fail).
- **`UNSUPPORTED`** (exit code `4`): The attached device or target build lacks a required capability (e.g., emulator network delay on a physical phone, or instrumentation requested when disabled).

## Observation vs. Verification

- **`OBSERVED` (`adapter: ui`)**: Confirms what rendered on screen (e.g. `"Saved locally"`). Useful for UX checks, never enough to prove durable persistence.
- **`VERIFIED` (`adapter: system | instrumentation | backend_fixture`)**: Confirms OS process/logcat health, Room database & outbox rows via `ResilTraceProbe`, or server-side record counts via a test fixture.

## Integrating `ResilTraceProbe` into Your App

1. Add `android/probe-sdk` as a **`debugImplementation`** dependency—never `implementation`.
2. Subclass `ResilTraceProbeProvider` in `src/debug/`, register your `StateProbeHandler` returning `ProbeSnapshot`, and declare the provider in `src/debug/AndroidManifest.xml` with `android:authorities="${applicationId}.resiltrace.probe"`.
3. Enable `probes.instrumentation.enabled: true` in your scenario YAML.
