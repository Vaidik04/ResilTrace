# Evidence Bundle Format

Every `resiltrace run` creates a local directory under `resiltrace-results/<YYYYMMDD-HHMMSS>_<scenario_id>_<hex>/`:

```text
resiltrace-results/20261205-123000_offline-create-and-recover_a1b2c3/
├── report.html            # Self-contained visual timeline + diagnosis + screenshots
├── result.json            # Versioned RunResult JSON for CI parsing
├── scenario.yaml          # Frozen copy of exact scenario + resolved seed
├── logs/
│   ├── logcat.txt         # Redacted logcat for the run window
│   ├── device-events.json # Lifecycle, power, and permission mutations
│   └── network-events.json# Injected network profile changes and scheduled offsets
├── screenshots/
│   ├── 01_after_offline_save.png
│   └── 02_after_reconnect_sync.png
└── metadata/
    ├── device.json        # Serial, model, API level, capability flags
    ├── application.json   # Package, versionName, versionCode, debuggable flag
    └── execution.json     # ResilTrace version, seed, host OS, duration
```

## Redaction

Before writing `logcat.txt`, `result.json`, `timeline`, or metadata, `ArtifactRedactor` masks Bearer tokens, JWTs, and `password`/`token`/`api_key` assignments with `[REDACTED]`. You can append custom regexes under `scenario.redaction.patterns` or disable screenshots altogether via `scenario.redaction.disable_screenshots: true`.
