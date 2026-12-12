# Scenarios Reference

ResilTrace scenarios are `version: 1` YAML files validated against [schemas/scenario.schema.json](../schemas/scenario.schema.json) via Pydantic before touching any device.

## Top-Level Sections

- **`app`**: Target `package`, optional `apk`, `install_mode` (`always | if_missing | never`), and `clear_data_before_run`.
- **`driver`**: `type` (`maestro | adb_ui | none`) and `flows_dir`.
- **`probes`**: Optional `instrumentation` (`enabled`, `authority`) and `backend_fixture` (`base_url`, `verify_endpoint`, `reset_endpoint`, `reset_before_run`). Omit both for pure black-box testing.
- **`scenario`**: `id`, `seed`, `timeout_seconds`, `redaction` (`patterns`, `disable_screenshots`), and ordered `steps`.

## Supported Step Actions

| Action | Required Fields | Notes |
| :--- | :--- | :--- |
| `app.launch` | — | Launches app and records initial PID |
| `app.restart` | optional `mode` | `force_stop_and_launch` (default) or `process_kill` |
| `fault.inject` | `module`, optional `profile`/`params` | Modules: `offline`, `lifecycle`, `power`, `permissions` |
| `fault.restore` | `module` | Pops matching active faults from `CleanupStack` |
| `probe.configure` | optional `mode` | Calls `set_debug_mode` on `ResilTraceProbe` (e.g. `drop_outbox_on_error`) |
| `backend.fault` | optional `params` | Configures backend fixture faults (`drop_after_commit`, `fail_next_n`, `delay_ms`) |
| `ui.run` | `flow`, optional `params` | Runs Maestro or `adb_ui` flow |
| `wait_for` | `source`, `condition` | Polls until condition passes or `timeout_seconds` expires |
| `assert` | `adapter`, `check` | Evaluates once; sets `PASS` or `FAIL` (`INCONCLUSIVE` on probe error) |
| `evidence.capture` | optional `label` | Captures PNG screenshot via `adb exec-out screencap -p` |
| `sleep` | `duration_seconds` | Explicit pause when needed |

## Seeded Determinism

Set `scenario.seed` (or pass `--seed <int>` to `resiltrace run`). Intermittent profiles (`unstable_wifi`, `randomized_loss`) draw all transition delays from `random.Random(seed)`, and `resiltrace replay <run_id>` re-runs the frozen `scenario.yaml` with the saved seed.
