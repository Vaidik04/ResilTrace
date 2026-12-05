# Supported Devices & Capabilities

ResilTrace probes connected devices at runtime via `resiltrace devices` and refuses unsupported faults cleanly with exit code `4` (`UNSUPPORTED`) rather than faking support.

| Capability | Android Emulator (API 26–36) | Physical Device (USB Debug) | Rooted Physical Device |
| :--- | :--- | :--- | :--- |
| App install / launch / `force-stop` / `am kill` | Supported | Supported | Supported |
| Wi-Fi & mobile data toggles (`svc wifi` / `svc data`) | Supported | Supported (OEM behavior may vary) | Supported |
| Latency & bandwidth shaping (`emulator console`) | Supported (requires `~/.emulator_console_auth_token`) | Unsupported (`UNSUPPORTED`) | Unsupported (`UNSUPPORTED`) |
| Seeded intermittent Wi-Fi flapping | Supported | Supported | Supported |
| Doze & App Standby (`deviceidle` / `am set-inactive`) | Supported | Supported | Supported |
| Runtime permissions (`pm grant` / `pm revoke`) | Supported | Supported | Supported |
| `ResilTraceProbe` DB/outbox inspection | Supported (debug build) | Supported (debug build) | Supported (debug build) |
