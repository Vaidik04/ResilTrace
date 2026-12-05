# Keep probe classes intact in debug/androidTest builds; this SDK must never be shipped in release.
-keep class dev.resiltrace.probe.** { *; }
