# ResilTrace

**Don't just test the happy path. Prove that your Android app recovers.**

ResilTrace is an open-source Android reliability testing and recovery verification framework. It coordinates real-world failures (network drops, slow/flaky connections, lifecycle kills, Doze mode, and permission revocations) around your app flows, verifies that local data and sync queues survive, and leaves behind a deterministic evidence bundle so you can replay any failure on demand.

> Detailed setup, architecture notes, and examples are evolving alongside the codebase in [docs/](docs/).
