#!/usr/bin/env bash
# Read-only health report for the lab. Unlike verify_env.sh, it never re-provisions the
# host or restarts anything. Exits 1 if there is a problem.
#
# Usage: env_status.sh [host]
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST="${1:-pi}"
MIN_FREE_MB="${EKSPLAIN_MIN_FREE_MB:-400}"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/eksplain-config}"
problems=0
problem() { echo "[env-status] PROBLEM: $*"; problems=1; }
ok() { echo "[env-status] ok: $*"; }

ready="$(kubectl --request-timeout=10s get nodes \
  -o jsonpath='{.items[0].status.conditions[?(@.type=="Ready")].status}' 2>/dev/null || true)"
if [[ "${ready}" == "True" ]]; then ok "node Ready"; else problem "node is not Ready or the cluster is unreachable"; fi

if baseline="$(bash "${ROOT_DIR}/deploy/lab_baseline.sh")"; then
  ok "clean baseline"
else
  problem "not in the clean baseline state:"
  echo "${baseline}"
fi

# The in-cluster backend scans both k3s and moto, so its health covers them too.
ip="$(ssh -G "${HOST}" | awk '/^hostname /{print $2}')"
health="$(curl -sS --max-time 10 "http://${ip}:30080/api/health" 2>&1 || true)"
for flag in k8s_reachable aws_reachable; do
  if [[ "$(jq -r ".${flag}" <<<"${health}" 2>/dev/null || true)" == "true" ]]; then
    ok "dashboard reports ${flag}"
  else
    problem "dashboard does not report ${flag}: ${health}"
  fi
done

free_mb="$(ssh -o BatchMode=yes -o ConnectTimeout=5 "${HOST}" \
  "awk '/^MemAvailable/{print int(\$2/1024)}' /proc/meminfo" 2>/dev/null || true)"
if [[ ! "${free_mb}" =~ ^[0-9]+$ ]]; then
  problem "cannot read memory on ${HOST} over ssh"
elif [[ "${free_mb}" -lt "${MIN_FREE_MB}" ]]; then
  problem "only ${free_mb} MB memory available (minimum ${MIN_FREE_MB})"
else
  ok "${free_mb} MB memory available"
fi

exit "${problems}"
