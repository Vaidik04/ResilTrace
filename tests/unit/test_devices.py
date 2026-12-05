"""Unit tests for ADB parsing, emulator console TCP client, and device selection."""

from __future__ import annotations

import socket
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from resiltrace.devices.adb import parse_adb_devices_output
from resiltrace.devices.capabilities import probe_capabilities
from resiltrace.devices.emulator import EmulatorConsole, parse_emulator_port
from resiltrace.devices.manager import DeviceManager, DeviceSelectionError


def test_parse_adb_devices_output() -> None:
    sample = (
        "List of devices attached\n"
        "emulator-5554          device product:sdk_gphone64_x86_64 "
        "model:sdk_gphone64_x86_64 device:emu64xa transport_id:1\n"
        "R5CX123456A            unauthorized transport_id:2\n"
    )
    devices = parse_adb_devices_output(sample)
    assert len(devices) == 2
    assert devices[0].serial == "emulator-5554"
    assert devices[0].is_online is True
    assert devices[0].model == "sdk_gphone64_x86_64"
    assert devices[1].is_online is False


def test_parse_emulator_port() -> None:
    assert parse_emulator_port("emulator-5554") == 5554
    assert parse_emulator_port("R5CX123456A") is None


def test_emulator_console_auth_and_command(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("secret-token-123\n", encoding="utf-8")
    received: list[str] = []

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def server_loop() -> None:
        conn, _ = srv.accept()
        with conn:
            conn.sendall(b"Android Console: Authentication required\nOK\n")
            auth_line = conn.recv(1024).decode("utf-8").strip()
            received.append(auth_line)
            conn.sendall(b"OK\n")
            cmd_line = conn.recv(1024).decode("utf-8").strip()
            received.append(cmd_line)
            conn.sendall(b"OK\n")

    t = threading.Thread(target=server_loop, daemon=True)
    t.start()
    try:
        console = EmulatorConsole(port, token_path=token_file)
        console.set_network_delay("1000")
    finally:
        t.join(timeout=2.0)
        srv.close()

    assert received == ["auth secret-token-123", "network delay 1000"]


def test_resolve_device_fails_when_ambiguous() -> None:
    mock_adb = MagicMock()
    mock_adb.list_devices.return_value = parse_adb_devices_output(
        "List of devices attached\nemulator-5554 device\nemulator-5556 device\n"
    )
    mgr = DeviceManager(adb=mock_adb)
    with pytest.raises(DeviceSelectionError, match="Multiple devices online"):
        mgr.resolve_device()


def test_probe_capabilities_physical_device() -> None:
    mock_adb = MagicMock()
    props = {
        "ro.product.model": "Pixel_7",
        "ro.build.version.sdk": "34",
        "ro.build.version.release": "14",
        "ro.kernel.qemu": "0",
        "ro.hardware": "qcom",
    }
    mock_adb.getprop.side_effect = lambda _s, p: props.get(p, "")
    mock_adb.shell.return_value = ""

    caps = probe_capabilities(mock_adb, "R5CX123456A")
    assert caps.is_emulator is False
    assert caps.emulator_console_available is False
    assert caps.api_level == 34
    assert caps.airplane_mode_supported is False
