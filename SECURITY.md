# Security & Privacy Policy

ResilTrace is built around a **local-first** testing workflow. Because test runs often capture logcat output, screenshots, and database probe snapshots that can contain sensitive test data, tokens, or PII, the project enforces the following boundaries:

## Core Guarantees

1. **No automatic uploads:** ResilTrace never uploads APKs, screenshots, logcat files, probe responses, or HTML/JSON reports to external services.
2. **Debug-only instrumentation:** `ResilTraceProbe` enforces `ApplicationInfo.FLAG_DEBUGGABLE` at runtime and belongs exclusively in `debugImplementation` / `androidTestImplementation` dependencies—never in release builds.
3. **Explicit target selection:** Fault controllers act only on the explicitly selected or sole attached Android serial (`--device`), and log every state mutation to `logs/device-events.json`.
4. **Automatic device cleanup:** Device modifications (network, Doze, battery spoofing, permissions) are pushed onto a LIFO cleanup stack and restored in `finally` blocks and signal handlers.
5. **Artifact redaction:** Logcat lines and report metadata pass through configurable regex redaction rules before hitting disk (`resiltrace-results/`).

## Reporting a Vulnerability

If you discover a security issue in ResilTrace or `android/probe-sdk`, please avoid filing a public exploit issue first. Reach out directly via email (`vaidik.gandhi1@gmail.com`) with reproduction details and affected versions.
