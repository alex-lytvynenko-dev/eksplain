"""pydantic-settings configuration, env prefix KDIAG_."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KDIAG_", extra="ignore")

    # Scan loop
    scan_interval_seconds: int = 60

    # AWS / moto
    aws_endpoint_url: str | None = None
    aws_region: str = "us-east-1"

    # CORS (dev mode: Vite on the Mac talking to the backend dev server, DECISIONS D12)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # pvc.unbound: grace period (seconds) a PVC may sit Pending before it's a
    # candidate fault (DECISIONS D15). KDIAG_PVC_GRACE_PERIOD_S.
    pvc_grace_period_s: int = 120

    # eks.cni.ip_exhaustion: a subnet is a candidate fault once its
    # AvailableIpAddressCount drops below this (DECISIONS D22). KDIAG_SUBNET_LOW_IP_THRESHOLD.
    subnet_low_ip_threshold: int = 20

    # eks.lb_controller: grace period (seconds) a type: LoadBalancer Service may sit
    # with no status.loadBalancer.ingress before it's a candidate fault (DECISIONS
    # D22). KDIAG_LB_GRACE_PERIOD_S.
    lb_grace_period_s: int = 60

    # App metadata
    version: str = "0.1.0"

    # Phase 5: path to the built frontend's static assets (Vite's `dist/`,
    # renamed `frontend-dist/` inside the Docker build context per DECISIONS D17).
    # Relative paths are resolved against the process's current working directory
    # at startup. If the directory doesn't exist (e.g. `uvicorn --reload` run
    # directly from `backend/` in dev mode, as Phases 2-4 did, with no frontend
    # build present), `main.py` skips mounting it entirely rather than failing.
    # KDIAG_FRONTEND_DIST_PATH.
    frontend_dist_path: str = "frontend-dist"


settings = Settings()
