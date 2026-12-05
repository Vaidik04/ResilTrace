"""Direct TCP client for the Android Emulator console (port 5554..5584)."""

from __future__ import annotations

import re
import socket
from pathlib import Path


class EmulatorConsoleError(RuntimeError):
    """Raised when authenticating with or issuing commands to the emulator console fails."""


def parse_emulator_port(serial: str) -> int | None:
    """Extract TCP console port from an emulator serial like `emulator-5554`."""
    match = re.fullmatch(r"emulator-(\d+)", serial.strip())
    if not match:
        return None
    return int(match.group(1))


def read_console_auth_token(token_path: Path | None = None) -> str | None:
    """Read `~/.emulator_console_auth_token` if present."""
    path = token_path or (Path.home() / ".emulator_console_auth_token")
    if not path.exists():
        return None
    token = path.read_text(encoding="utf-8").strip()
    return token or None


class EmulatorConsole:
    """Minimal authenticated TCP client for emulator `network` and `gsm` commands.

    Using the console TCP socket directly avoids platform quoting quirks in `adb emu`
    and validates explicit `OK` / `KO:` lines per command.
    """

    def __init__(
        self,
        port: int,
        *,
        host: str = "127.0.0.1",
        token_path: Path | None = None,
        timeout: float = 5.0,
    ) -> None:
        self.port = port
        self.host = host
        self.token_path = token_path
        self.timeout = timeout

    def is_reachable(self) -> bool:
        """Check whether the emulator console port accepts connections and authenticates."""
        try:
            self.send_command("ping")
            return True
        except EmulatorConsoleError:
            return False

    def send_command(self, command: str) -> str:
        """Connect, authenticate if prompted, run a single console command, and close."""
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.settimeout(self.timeout)
                banner = self._read_until_ok(sock)
                if "Authentication required" in banner:
                    token = read_console_auth_token(self.token_path)
                    if not token:
                        raise EmulatorConsoleError(
                            "Emulator console requires auth token at ~/.emulator_console_auth_token"
                        )
                    self._send_line(sock, f"auth {token}")
                    auth_resp = self._read_until_ok(sock)
                    if "KO:" in auth_resp:
                        raise EmulatorConsoleError(f"Emulator console auth rejected: {auth_resp}")

                self._send_line(sock, command)
                resp = self._read_until_ok(sock)
                if "KO:" in resp:
                    raise EmulatorConsoleError(
                        f"Emulator command '{command}' failed: {resp.strip()}"
                    )
                return resp
        except OSError as exc:
            raise EmulatorConsoleError(
                f"Failed to connect to emulator console {self.host}:{self.port}: {exc}"
            ) from exc

    def set_network_delay(self, delay_spec: str) -> None:
        """Set latency profile or millisecond range (e.g. 'none', 'gprs', '1000', '800:1200')."""
        self.send_command(f"network delay {delay_spec}")

    def set_network_speed(self, speed_spec: str) -> None:
        """Set bandwidth limit or profile (e.g. 'full', 'edge', 'umts', '256:512')."""
        self.send_command(f"network speed {speed_spec}")

    def set_gsm_data(self, state: str) -> None:
        """Toggle virtual cellular data ('on', 'off', 'home', 'denied')."""
        self.send_command(f"gsm data {state}")

    @staticmethod
    def _send_line(sock: socket.socket, line: str) -> None:
        sock.sendall((line.strip() + "\n").encode("utf-8"))

    @staticmethod
    def _read_until_ok(sock: socket.socket) -> str:
        chunks: list[str] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            text = data.decode("utf-8", errors="replace")
            chunks.append(text)
            joined = "".join(chunks)
            if "\nOK" in joined or joined.startswith("OK") or "KO:" in joined:
                break
        return "".join(chunks)
