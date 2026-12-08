# ResilTrace

**Don't just test whether your Android app works on a good connection. Prove it recovers when things break.**

ResilTrace is a local-first reliability testing and recovery verification framework for Android. Instead of manually toggling airplane mode, digging through logcat, and guessing whether an offline write survived a restart, you define one declarative scenario. ResilTrace injects the failures, drives your app, inspects real local/backend state, cleans up the device afterward, and writes a reproducible evidence bundle.

---

## Why I Built This

Most Android test suites check the happy path: launch screen, tap Save, assert `"Saved"` appears on screen, green checkmark.

In real apps—especially offline-first, field-work, messaging, or payment apps—that happy-path check hides nasty bugs:

- A UI toast says `"Saved"` while the local sync outbox quietly drops the item on a socket timeout.
- A user edits a record offline, Android reclaims the background process, and the edit disappears on restart.
- A slow response causes a retry after the server already committed, creating duplicate records.

Android already gives us `adb`, the emulator console, UI Automator, Maestro, Doze commands, and `pm revoke`. What's missing is one local runner that coordinates failure injection *around* user actions, checks invariants *after* recovery, and leaves behind an exact seed + evidence trail so you can reproduce a flaky failure twice in a row.

---

## What ResilTrace Actually Does

```
Scenario YAML (seed + steps + invariants)
   │
   ├─► Device Manager ─────────► Probes ADB / Emulator Console capabilities first
   ├─► Fault Labs ─────────────► OfflineLab · LifecycleLab · PowerLab · PermissionLab
   │                              (every mutation pushes a rollback onto a LIFO CleanupStack)
   ├─► UI Driver ──────────────► Maestro CLI or built-in ADB UIAutomator fallback
   ├─► Verification Engine ────► System logs + Debug ResilTraceProbe + Backend Fixture
   └─► Evidence & Reports ─────► Redacted logcat, screenshots, timeline, result.json, report.html
```

### Four Honest Outcomes (Not Just Pass/Fail)

| Status | Exit Code | Meaning |
| :--- | :---: | :--- |
| `PASS` | `0` | All required assertions passed and device cleanup verified. |
| `FAIL` | `1` | An invariant failed (e.g., lost outbox row, duplicate backend write) or an unhandled crash/ANR occurred. |
| `INCONCLUSIVE` | `3` | A probe or test fixture couldn't answer reliably—never silently treated as passing. |
| `UNSUPPORTED` | `4` | Requested fault isn't supported on that target (e.g., emulator bandwidth shaping on a physical phone). |

ResilTrace also separates **observed** surface checks (`adapter: ui` saw `"Saved locally"`) from **verified** state checks (`adapter: instrumentation` confirmed `outbox.pendingCount == 1` in Room, and `adapter: backend_fixture` confirmed `notes.countByClientId("note-1042") == 1`).

---

## Quickstart

### 1. Install locally

Requires Python 3.11+ and Android `adb` on your `PATH` (or inside your standard Android SDK directory).

```powershell
git clone https://github.com/Vaidik04/ResilTrace.git
cd ResilTrace
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

resiltrace doctor
resiltrace devices
```

### 2. Try the Offline Notes demo

`sample-app/` includes **Offline Notes** (Kotlin, Jetpack Compose, Room, WorkManager) paired with a local FastAPI + SQLite test fixture (`sample-app/backend-fixture/`).

Start the local backend fixture:

```powershell
python sample-app/backend-fixture/server.py --port 8787
```

Run a single scenario or an entire directory suite on an emulator:

```powershell
resiltrace validate scenarios/offline/offline-create-and-recover.yaml
resiltrace run scenarios/offline/offline-create-and-recover.yaml --device emulator-5554

# Or run all scenarios in a directory and list recent runs
resiltrace run scenarios/offline/ --device emulator-5554
resiltrace runs
```

Open `resiltrace-results/<run-id>/report.html` to inspect the timestamped timeline, screenshots, assertions, and replay command (`resiltrace replay <run-id>`).

If a scenario ever gets killed mid-run before cleanup finishes, reset the device state manually with:

```powershell
resiltrace cleanup --device emulator-5554
```

---

## Writing a Scenario

```yaml
version: 1
app:
  package: com.resiltrace.offlinenotes
  apk: ./sample-app/app/build/outputs/apk/debug/app-debug.apk
driver:
  type: adb_ui              # maestro | adb_ui | none
  flows_dir: ./sample-app/flows
probes:
  instrumentation:
    enabled: true
  backend_fixture:
    base_url: http://127.0.0.1:8787

scenario:
  id: offline-create-and-recover
  seed: 1042
  steps:
    - id: launch
      action: app.launch
    - id: go_offline
      action: fault.inject
      module: offline
      profile: airplane_disconnect
    - id: create_note
      action: ui.run
      flow: create-note.adb.yaml
      params:
        title: "Offline Check 1042"
        body: "Saved while disconnected"
    - id: verify_outbox_queued
      action: assert
      adapter: instrumentation
      check: outbox.pendingCount == 1
    - id: cold_restart
      action: app.restart
      mode: force_stop_and_launch
    - id: reconnect
      action: fault.restore
      module: offline
    - id: wait_sync
      action: wait_for
      source: instrumentation
      condition: outbox.pendingCount == 0
      timeout_seconds: 30
    - id: assert_no_crash
      action: assert
      adapter: system
      check: app.crashed == false
```

---

## Fault Modules Included

- **OfflineLab (`offline`):** `airplane_disconnect`, `offline`, `online`, `high_latency`, `weak_mobile`, and seeded `unstable_wifi` / `randomized_loss`.
- **LifecycleLab (`lifecycle`):** Explicit separation of `activity_recreate`, `orientation_change`, `background_foreground`, `process_kill` (`am kill`), and `force_stop` (`am force-stop`).
- **PowerLab (`power`):** `doze` (`deviceidle force-idle` + battery unplug), `app_standby`, and `background_deny`.
- **PermissionLab (`permissions`):** Runtime `revoke` / `grant` with automatic restoration of prior grant state.

See [docs/supported-devices.md](docs/supported-devices.md) for what runs on Android Emulators vs. non-rooted physical phones.

---

## Project Layout

```text
resiltrace/          Core Python CLI, scenario engine, fault labs, adapters, evidence, reporting
android/probe-sdk/   Debug-only Kotlin ContentProvider SDK (enforces FLAG_DEBUGGABLE)
sample-app/          Offline Notes Kotlin/Compose/Room/WorkManager app + FastAPI backend fixture
scenarios/           Starter scenarios across offline, lifecycle, power, and permission failures
schemas/             Exported JSON Schema for scenario YAML validation
docs/                Architecture, getting started, verification model, and device matrix
tests/               Unit and fixture integration test suites
```

---

## Running Tests Locally

```powershell
pytest
ruff check resiltrace tests sample-app/backend-fixture
mypy resiltrace
```

---

## License

Apache-2.0 — see [LICENSE](LICENSE).
