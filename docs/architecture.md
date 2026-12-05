# Architecture

ResilTrace separates **host-side orchestration** (Python) from **device-side actions and state probes** (ADB, Emulator Console, UI drivers, and optional debug-only Kotlin instrumentation).

```
Developer / CI
   └─ resiltrace CLI (Typer)
        └─ ScenarioExecutor
             ├─ DeviceManager & Capability Probe (ADB + Emulator Console TCP)
             ├─ Fault Controllers + LIFO CleanupStack
             │    ├─ OfflineLab (svc wifi/data, emulator delay/speed, seeded intermittent)
             │    ├─ LifecycleLab (rotation, background/fg, am kill, force-stop)
             │    ├─ PowerLab (Doze force-idle, App Standby, RUN_IN_BACKGROUND)
             │    └─ PermissionLab (pm grant/revoke with baseline snapshot)
             ├─ UIAutomationAdapter (Maestro CLI or built-in ADB UIAutomator)
             ├─ VerificationEngine (System, UI, Instrumentation Probe, Backend Fixture)
             └─ EvidenceCollector + Redactor -> report.html + result.json
```

## Key Design Decisions

1. **Direct TCP for Emulator Console:** Emulator network shaping (`network delay`, `network speed`, `gsm data`) talks directly to `127.0.0.1:<port>` using `~/.emulator_console_auth_token` so responses (`OK` vs `KO:`) are validated cleanly across Windows and POSIX hosts.
2. **ADB `content call` for App Probes:** Instead of opening a TCP server inside the Android app (which creates port-collision and firewall issues), `ResilTraceProbeProvider` exposes `inspect_state` over Android's `ContentProvider.call()` and enforces `ApplicationInfo.FLAG_DEBUGGABLE != 0` at runtime.
3. **LIFO `CleanupStack`:** Every `fault.inject` step captures baseline device settings in `prepare()` and pushes its rollback + post-restore verifier onto a LIFO stack before mutating the device. `try/finally` and `SIGINT` handlers drain the stack even if a UI step fails or the developer hits `Ctrl+C`.
4. **AST-based Assertion Evaluator:** Scenario expressions like `outbox.pendingCount == 1` or `notes.countByClientId("note-1042") == 1` are parsed with Python's `ast.parse(..., mode="eval")` and evaluated against a restricted operator allowlist—never `eval()`.
