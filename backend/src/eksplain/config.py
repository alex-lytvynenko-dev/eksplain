"""pydantic-settings configuration, env prefix EKSPLAIN_."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from eksplain.models import Severity


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EKSPLAIN_", extra="ignore")

    # Scan loop
    scan_interval_seconds: int = 60

    # AWS / moto
    # EKSPLAIN_AWS_ENABLED: whether to collect AWS/EKS data at all. Unset (None)
    # keeps the original behaviour: collect only when an endpoint URL is set (the
    # moto lab). `true` collects against boto3's default per-service AWS endpoints
    # when no endpoint URL is set (real AWS). `false` turns AWS collection off.
    aws_enabled: bool | None = None
    # EKSPLAIN_AWS_ENDPOINT_URL: one endpoint for every AWS client (a moto server).
    # Leave unset (or empty) for real AWS, where each service has its own host.
    aws_endpoint_url: str | None = None
    aws_region: str = "us-east-1"
    # EKSPLAIN_EKS_CLUSTER_NAME: the EKS cluster the AWS collector describes. The
    # default matches the cluster the moto lab seeds (deploy/moto_seed.py).
    eks_cluster_name: str = "demo"

    # CORS (dev mode: Vite on the Mac talking to the backend dev server)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # pvc.unbound: grace period (seconds) a PVC may sit Pending before it's a
    # candidate fault. EKSPLAIN_PVC_GRACE_PERIOD_S.
    pvc_grace_period_s: int = 120

    # eks.cni.ip_exhaustion: a subnet is a candidate fault once its
    # AvailableIpAddressCount drops below this. EKSPLAIN_SUBNET_LOW_IP_THRESHOLD.
    subnet_low_ip_threshold: int = 20

    # svc.noendpoints: a Service younger than this may still be waiting for its pods.
    # EKSPLAIN_SVC_GRACE_PERIOD_S.
    svc_grace_period_s: int = 60

    # eks.lb_controller: grace period (seconds) a type: LoadBalancer Service may sit
    # with no status.loadBalancer.ingress before it's a candidate fault. EKSPLAIN_LB_GRACE_PERIOD_S.
    lb_grace_period_s: int = 60

    # pod.probes: how recent a Warning/Unhealthy liveness event must
    # be -- relative to the newest event timestamp seen anywhere in the same scan's
    # snapshot, not wall-clock `now()` (keeps the check pure/fixture-stable) -- to
    # still count as evidence of an ongoing probe failure. Older events are treated
    # as stale and ignored. EKSPLAIN_PROBE_EVENT_RECENCY_S.
    probe_event_recency_s: int = 900

    # /api/health: number of consecutive failed k8s collection
    # attempts before GET /api/health starts returning 503 (so the Helm chart's
    # readiness/liveness probes can actually detect and act on it), rather than
    # flapping to unhealthy on a single transient scan failure. EKSPLAIN_K8S_UNREACHABLE_THRESHOLD.
    k8s_unreachable_threshold: int = 2

    # Findings history and mutes (SQLite). EKSPLAIN_DB_PATH; ":memory:" keeps them
    # only until the process stops. EKSPLAIN_HISTORY_RETENTION_DAYS.
    db_path: str = "~/.eksplain/history.db"
    history_retention_days: int = 30

    # Alerts: POST new findings to a webhook (Slack incoming webhooks work as they are).
    # Empty turns alerts off. The URL is a secret: it is never logged or returned.
    alert_webhook_url: str | None = None
    # EKSPLAIN_ALERT_MIN_SEVERITY: the least severe finding worth a message.
    alert_min_severity: Severity = Severity.HIGH
    # EKSPLAIN_ALERT_DELAY_SECONDS: how long a fault must last before it is sent,
    # so that a pod that recovers by itself sends nothing.
    alert_delay_seconds: int = 120
    # EKSPLAIN_PUBLIC_URL: the dashboard's address, linked from the message.
    public_url: str | None = None

    # App metadata
    version: str = "0.3.1"

    # Path to the built frontend's static assets (Vite's `dist/`,
    # renamed `frontend-dist/` inside the Docker build context).
    # Relative paths are resolved against the process's current working directory
    # at startup. If the directory doesn't exist (e.g. `uvicorn --reload` run
    # directly from `backend/` in dev mode, as Phases 2-4 did, with no frontend
    # build present), `main.py` skips mounting it entirely rather than failing.
    # EKSPLAIN_FRONTEND_DIST_PATH.
    frontend_dist_path: str = "frontend-dist"

    @property
    def aws_endpoint(self) -> str | None:
        """The endpoint URL to pass to boto3, or None for AWS's default endpoints.
        An empty string (e.g. a Helm value set to "") counts as unset."""
        return self.aws_endpoint_url or None

    @property
    def aws_collection_enabled(self) -> bool:
        """Whether a scan should attempt AWS/EKS collection. An explicit
        EKSPLAIN_AWS_ENABLED wins; otherwise collection runs only when an endpoint
        URL is configured (backward compatible with the moto-only behaviour)."""
        if self.aws_enabled is not None:
            return self.aws_enabled
        return self.aws_endpoint is not None


settings = Settings()
