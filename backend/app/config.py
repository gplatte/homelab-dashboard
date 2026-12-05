"""Runtime settings: secrets from the environment, layout from config/dashboard.json."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    pve_url: str
    pve_token: str          # "user@realm!tokenid=secret"
    ha_url: str
    ha_token: str
    password_hash: str      # scrypt$<salt-hex>$<hash-hex>, see app.hashpw
    secret_key: str
    verify_tls: bool
    auth_enabled: bool
    layout: dict = field(default_factory=dict)


def load() -> Settings:
    cfg_dir = Path(__file__).resolve().parents[2] / "config"
    default = cfg_dir / "dashboard.json"
    cfg_path = Path(os.environ.get("DASH_CONFIG", default if default.exists() else cfg_dir / "dashboard.example.json"))
    return Settings(
        pve_url=os.environ["PVE_URL"].rstrip("/"),
        pve_token=os.environ.get("PVE_TOKEN", ""),
        ha_url=os.environ.get("HA_URL", "").rstrip("/"),
        ha_token=os.environ.get("HA_TOKEN", ""),
        password_hash=os.environ.get("DASH_PASSWORD_HASH", ""),
        secret_key=os.environ.get("DASH_SECRET_KEY", ""),
        verify_tls=os.environ.get("VERIFY_TLS", "false").lower() == "true",
        auth_enabled=os.environ.get("DASH_AUTH", "on").lower() != "off",
        layout=json.loads(cfg_path.read_text()),
    )
