"""Persistent LAN Access configuration, IPv4 discovery, HMAC session cookies, and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import get_data_dir

LAN_CONFIG_FILENAME = "lan_config.json"
LAN_COOKIE_NAME = "cbt_lan_session"
LAN_COOKIE_MAX_AGE = 43200  # 12 hours
DEFAULT_LAN_PORT = 8088
MIN_LAN_PORT = 1024
MAX_LAN_PORT = 65535

_PIN_RE = re.compile(r"^\d{4,8}$")


@dataclass(slots=True)
class LanConfig:
    enabled: bool
    port: int
    pin: str
    pin_required: bool
    secret: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "port": int(self.port),
            "pin": str(self.pin),
            "pin_required": bool(self.pin_required),
            "secret": str(self.secret),
        }


def generate_random_pin(length: int = 6) -> str:
    """Generate a cryptographically secure numeric PIN (default 6 digits)."""
    if length < 4 or length > 8:
        raise ValueError("Panjang PIN harus antara 4 hingga 8 digit.")
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def generate_secret() -> str:
    """Generate a 32-byte random hex secret for HMAC cookie signing."""
    return secrets.token_hex(32)


def validate_port(port: Any) -> int:
    """Validate LAN TCP port within unprivileged range 1024..65535."""
    if isinstance(port, bool):
        raise ValueError("Port harus berupa angka antara 1024 dan 65535.")
    try:
        port_int = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError("Port harus berupa angka antara 1024 dan 65535.") from exc
    if port_int < MIN_LAN_PORT or port_int > MAX_LAN_PORT:
        raise ValueError(f"Port harus berada di rentang {MIN_LAN_PORT} sampai {MAX_LAN_PORT}.")
    return port_int


def validate_pin(pin: Any) -> str:
    """Validate LAN access PIN (4 to 8 numeric digits)."""
    if not isinstance(pin, str):
        raise ValueError("PIN harus berupa teks 4 hingga 8 digit angka.")
    cleaned = pin.strip()
    if not _PIN_RE.match(cleaned):
        raise ValueError("PIN harus terdiri dari 4 hingga 8 digit angka (0-9).")
    return cleaned


def get_lan_config_path(data_dir: Path | None = None) -> Path:
    base = Path(data_dir) if data_dir is not None else get_data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / LAN_CONFIG_FILENAME


def _default_lan_config() -> LanConfig:
    return LanConfig(
        enabled=False,
        port=DEFAULT_LAN_PORT,
        pin=generate_random_pin(6),
        pin_required=True,
        secret=generate_secret(),
    )


def save_lan_config(cfg: LanConfig, data_dir: Path | None = None) -> LanConfig:
    """Validate and atomically persist `lan_config.json`."""
    validated = LanConfig(
        enabled=bool(cfg.enabled),
        port=validate_port(cfg.port),
        pin=validate_pin(cfg.pin),
        pin_required=bool(cfg.pin_required),
        secret=cfg.secret.strip() if isinstance(cfg.secret, str) and len(cfg.secret.strip()) >= 32 else generate_secret(),
    )
    path = get_lan_config_path(data_dir)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(validated.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_path, path)
    return validated


def load_lan_config(data_dir: Path | None = None) -> LanConfig:
    """Load `lan_config.json`, creating a secure default file if absent or corrupted."""
    path = get_lan_config_path(data_dir)
    if not path.is_file():
        return save_lan_config(_default_lan_config(), data_dir=data_dir)

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("lan_config.json bukan objek JSON")
    except Exception:
        return save_lan_config(_default_lan_config(), data_dir=data_dir)

    dirty = False
    enabled = bool(raw.get("enabled", False))
    pin_required = bool(raw.get("pin_required", True))

    try:
        port = validate_port(raw.get("port", DEFAULT_LAN_PORT))
    except ValueError:
        port = DEFAULT_LAN_PORT
        dirty = True

    try:
        pin = validate_pin(raw.get("pin"))
    except ValueError:
        pin = generate_random_pin(6)
        dirty = True

    secret = raw.get("secret")
    if not isinstance(secret, str) or len(secret.strip()) < 32:
        secret = generate_secret()
        dirty = True
    else:
        secret = secret.strip()

    cfg = LanConfig(
        enabled=enabled,
        port=port,
        pin=pin,
        pin_required=pin_required,
        secret=secret,
    )
    if dirty:
        return save_lan_config(cfg, data_dir=data_dir)
    return cfg


def update_lan_config(
    *,
    data_dir: Path | None = None,
    enabled: bool | None = None,
    port: int | None = None,
    pin: str | None = None,
    pin_required: bool | None = None,
    regenerate_pin: bool = False,
) -> LanConfig:
    """Update one or more fields of `lan_config.json` and persist atomically."""
    current = load_lan_config(data_dir=data_dir)
    next_pin = current.pin
    if regenerate_pin:
        next_pin = generate_random_pin(6)
    elif pin is not None:
        next_pin = validate_pin(pin)

    updated = LanConfig(
        enabled=current.enabled if enabled is None else bool(enabled),
        port=current.port if port is None else validate_port(port),
        pin=next_pin,
        pin_required=current.pin_required if pin_required is None else bool(pin_required),
        secret=current.secret,
    )
    return save_lan_config(updated, data_dir=data_dir)


def _is_usable_lan_ip(ip_str: str) -> bool:
    """Return True if `ip_str` is a valid non-loopback, non-link-local IPv4 address."""
    try:
        addr = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return False
    if addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast:
        return False
    return True


def _ip_sort_key(ip_str: str, primary_ip: str | None) -> tuple[int, tuple[int, ...]]:
    """Order private RFC1918 LAN addresses first (primary outbound IP at the very front)."""
    addr = ipaddress.IPv4Address(ip_str)
    octets = tuple(int(p) for p in ip_str.split("."))
    if primary_ip and ip_str == primary_ip:
        return (0, octets)
    if ip_str.startswith("192.168."):
        return (1, octets)
    if ip_str.startswith("10."):
        return (2, octets)
    if addr in ipaddress.IPv4Network("172.16.0.0/12"):
        return (3, octets)
    if addr.is_private:
        return (4, octets)
    return (5, octets)


def get_lan_ipv4_addresses() -> list[str]:
    """Detect local LAN IPv4 addresses using pure stdlib `socket` (100% offline-safe)."""
    candidates: set[str] = set()
    primary_ip: str | None = None

    # 1. Non-sending UDP socket connect to detect primary outbound LAN interface
    for probe_target in (("10.255.255.255", 1), ("192.0.2.1", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(probe_target)
            local_ip = sock.getsockname()[0]
            if _is_usable_lan_ip(local_ip):
                candidates.add(local_ip)
                if primary_ip is None:
                    primary_ip = local_ip
        except OSError:
            pass
        finally:
            sock.close()

    # 2. Merge with hostname-resolved IPv4 adapters
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for info in infos:
            sockaddr = info[4]
            if sockaddr and isinstance(sockaddr[0], str) and _is_usable_lan_ip(sockaddr[0]):
                candidates.add(sockaddr[0])
    except OSError:
        pass

    return sorted(candidates, key=lambda ip: _ip_sort_key(ip, primary_ip))


def _signing_key(cfg: LanConfig) -> bytes:
    """Derive HMAC key combining secret + PIN so changing PIN invalidates all old cookies."""
    return f"{cfg.secret}:{cfg.pin}".encode("utf-8")


def make_lan_session_token(cfg: LanConfig, *, issued_at: int | None = None) -> str:
    """Create a signed cookie value for an authenticated LAN client session."""
    ts = int(time.time()) if issued_at is None else int(issued_at)
    payload = str(ts)
    digest = hmac.new(_signing_key(cfg), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{digest}"


def verify_lan_session_token(
    token: str | None,
    cfg: LanConfig,
    *,
    max_age: int = LAN_COOKIE_MAX_AGE,
    now: int | None = None,
) -> bool:
    """Verify an HMAC-SHA256 LAN session cookie token in constant time."""
    if not token or not isinstance(token, str) or "." not in token:
        return False
    ts_str, provided_sig = token.split(".", 1)
    if not ts_str.isdigit() or len(provided_sig) != 64:
        return False

    issued_at = int(ts_str)
    current_ts = int(time.time()) if now is None else int(now)
    age = current_ts - issued_at
    if age < -60 or age > max_age:
        return False

    expected_sig = hmac.new(
        _signing_key(cfg),
        ts_str.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig.lower(), expected_sig.lower())


def verify_pin_value(submitted_pin: str, expected_pin: str) -> bool:
    """Constant-time PIN comparison."""
    return hmac.compare_digest(
        submitted_pin.strip().encode("utf-8"),
        expected_pin.strip().encode("utf-8"),
    )


class PinRateLimiter:
    """In-memory per-IP sliding-window rate limiter to mitigate LAN PIN brute-force."""

    def __init__(self, *, max_failures: int = 10, window_seconds: float = 60.0) -> None:
        self._max_failures = max_failures
        self._window_seconds = window_seconds
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}

    def _prune(self, ip: str, now_mono: float) -> list[float]:
        cutoff = now_mono - self._window_seconds
        entries = [t for t in self._failures.get(ip, []) if t > cutoff]
        if entries:
            self._failures[ip] = entries
        else:
            self._failures.pop(ip, None)
        return entries

    def check_allowed(self, ip: str) -> tuple[bool, int]:
        """Return `(allowed, retry_after_seconds)`."""
        now_mono = time.monotonic()
        with self._lock:
            entries = self._prune(ip, now_mono)
            if len(entries) >= self._max_failures:
                retry_after = max(1, int(self._window_seconds - (now_mono - entries[0])) + 1)
                return False, retry_after
            return True, 0

    def record_failure(self, ip: str) -> None:
        now_mono = time.monotonic()
        with self._lock:
            entries = self._prune(ip, now_mono)
            entries.append(now_mono)
            self._failures[ip] = entries

    def reset(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)
