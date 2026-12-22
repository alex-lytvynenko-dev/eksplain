#!/usr/bin/env bash
# Idempotent VM provisioning for eksplain mock environment.
# Installs: docker, uv, moto server (systemd), k3s (single node, traefik/servicelb disabled).
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

echo "== packages =="
sudo apt-get update -y
sudo apt-get install -y curl ca-certificates jq
# Install docker.io only when no Docker is present. Hosts that already run Docker CE
# (e.g. a Raspberry Pi with other containers) would hit a package conflict with
# docker.io, and apt could remove the existing Docker install.
if command -v docker >/dev/null 2>&1; then
  echo "docker already installed ($(docker --version)), skipping docker.io"
else
  sudo apt-get install -y docker.io
fi

echo "== docker =="
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER" || true

echo "== uv =="
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

echo "== moto server (systemd) =="
uv tool install 'moto[server]' --python 3.12 >/tmp/uv_tool_install_moto.log 2>&1 || \
  uv tool upgrade moto >/tmp/uv_tool_install_moto.log 2>&1 || true
MOTO_BIN="$HOME/.local/bin/moto_server"
if [ ! -x "$MOTO_BIN" ]; then
  echo "moto_server not found at $MOTO_BIN after uv tool install" >&2
  cat /tmp/uv_tool_install_moto.log >&2 || true
  exit 1
fi

# moto keeps all state in memory, so every (re)start, including a host reboot, begins empty.
# Seed from ExecStartPost so the mock AWS data always comes back without a manual step. The
# interpreter is moto's own venv, which already has boto3, so this needs no network at boot.
DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MOTO_PYTHON="$(uv tool dir)/moto/bin/python"
MOTO_UNIT=/etc/systemd/system/eksplain-moto.service
MOTO_UNIT_BEFORE="$(cat "$MOTO_UNIT" 2>/dev/null || true)"
sudo tee "$MOTO_UNIT" >/dev/null <<EOF
[Unit]
Description=eksplain mock AWS (moto server)
After=network.target

[Service]
Type=simple
User=$USER
ExecStart=$MOTO_BIN -H 0.0.0.0 -p 5005
ExecStartPost=$MOTO_PYTHON $DEPLOY_DIR/moto_seed.py
TimeoutStartSec=180
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable eksplain-moto
if [ "$(cat "$MOTO_UNIT")" != "$MOTO_UNIT_BEFORE" ]; then
  sudo systemctl restart eksplain-moto
else
  sudo systemctl start eksplain-moto
fi
sudo systemctl is-active --quiet eksplain-moto

echo "== k3s =="
if ! systemctl is-active --quiet k3s 2>/dev/null; then
  VM_IP=$(hostname -I | awk '{print $1}')
  curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="server --tls-san ${VM_IP} --write-kubeconfig-mode 644 --disable traefik --disable servicelb" sh -
else
  echo "k3s already active, skipping install"
fi

echo "== wait for node Ready =="
# kubectl wait fails fast ("no matching resources found") if zero nodes exist yet, instead of
# waiting for them to appear -- so poll for node existence first, then wait for Ready.
for i in $(seq 1 60); do
  if [ "$(sudo k3s kubectl get nodes --no-headers 2>/dev/null | wc -l)" -gt 0 ]; then
    break
  fi
  sleep 3
done
sudo k3s kubectl wait --for=condition=Ready node --all --timeout=180s

echo "== resource snapshot =="
free -m
df -h /
sudo k3s kubectl top nodes 2>/dev/null || true

echo "== vm_provision: done =="
