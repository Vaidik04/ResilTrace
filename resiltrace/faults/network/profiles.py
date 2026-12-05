"""OfflineLab composable network profiles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NetworkProfile:
    """Parameterized connectivity, latency, and bandwidth condition."""

    name: str
    wifi_enabled: bool = True
    mobile_data_enabled: bool = True
    gsm_data: str = "on"
    delay_spec: str = "none"
    speed_spec: str = "full"
    intermittent: bool = False
    duration_seconds: float = 10.0
    min_phase_ms: int = 800
    max_phase_ms: int = 2200


BUILTIN_PROFILES: dict[str, NetworkProfile] = {
    "online": NetworkProfile(name="online"),
    "offline": NetworkProfile(
        name="offline",
        wifi_enabled=False,
        mobile_data_enabled=False,
        gsm_data="off",
    ),
    "airplane_disconnect": NetworkProfile(
        name="airplane_disconnect",
        wifi_enabled=False,
        mobile_data_enabled=False,
        gsm_data="off",
    ),
    "high_latency": NetworkProfile(
        name="high_latency",
        delay_spec="1000",
    ),
    "weak_mobile": NetworkProfile(
        name="weak_mobile",
        wifi_enabled=False,
        mobile_data_enabled=True,
        delay_spec="450",
        speed_spec="edge",
    ),
    "unstable_wifi": NetworkProfile(
        name="unstable_wifi",
        mobile_data_enabled=False,
        gsm_data="off",
        intermittent=True,
        duration_seconds=12.0,
        min_phase_ms=700,
        max_phase_ms=2000,
    ),
    "randomized_loss": NetworkProfile(
        name="randomized_loss",
        delay_spec="350",
        intermittent=True,
        duration_seconds=12.0,
        min_phase_ms=500,
        max_phase_ms=1600,
    ),
}


def resolve_network_profile(profile_name: str, params: dict[str, Any]) -> NetworkProfile:
    """Resolve a preset profile name and apply scenario parameter overrides."""
    base = BUILTIN_PROFILES.get(profile_name)
    if base is None:
        available = ", ".join(sorted(BUILTIN_PROFILES))
        raise ValueError(f"Unknown network profile '{profile_name}'. Available: {available}")

    delay_spec = str(params["latency_ms"]) if "latency_ms" in params else base.delay_spec
    speed_spec = str(params["speed"]) if "speed" in params else base.speed_spec
    return NetworkProfile(
        name=base.name,
        wifi_enabled=bool(params.get("wifi_enabled", base.wifi_enabled)),
        mobile_data_enabled=bool(params.get("mobile_data_enabled", base.mobile_data_enabled)),
        gsm_data=str(params.get("gsm_data", base.gsm_data)),
        delay_spec=delay_spec,
        speed_spec=speed_spec,
        intermittent=bool(params.get("intermittent", base.intermittent)),
        duration_seconds=float(params.get("duration_seconds", base.duration_seconds)),
        min_phase_ms=int(params.get("min_phase_ms", base.min_phase_ms)),
        max_phase_ms=int(params.get("max_phase_ms", base.max_phase_ms)),
    )
