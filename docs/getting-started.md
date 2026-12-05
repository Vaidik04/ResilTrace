# Getting Started

## Prerequisites

- **Python 3.11+** (`py -3.12` on Windows)
- **Android SDK Platform-Tools (`adb`)** on `PATH` or under standard SDK paths
- **Android Emulator** (recommended for network latency/bandwidth shaping) or USB-debugging device
- **Optional:** [Maestro CLI](https://docs.maestro.dev/) if running `driver.type: maestro` flows (otherwise use built-in `driver.type: adb_ui`)

## Install & Verify

```powershell
git clone https://github.com/Vaidik04/ResilTrace.git
cd ResilTrace
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

resiltrace doctor
```

## Run the Offline Notes Demo

1. Start the local test backend fixture:

```powershell
python sample-app/backend-fixture/server.py --port 8787
```

2. Build and install the debug APK onto a running emulator (e.g. `Pixel_6`):

```powershell
cd sample-app
.\gradlew :app:assembleDebug   # or gradle :app:assembleDebug
cd ..
```

3. Validate and run the flagship offline recovery scenario:

```powershell
resiltrace validate scenarios/offline/offline-create-and-recover.yaml
resiltrace run scenarios/offline/offline-create-and-recover.yaml --device emulator-5554
```

4. Inspect the generated `report.html` and `result.json` inside `resiltrace-results/<run-id>/`, or re-run with the exact same seed:

```powershell
resiltrace replay latest
```
