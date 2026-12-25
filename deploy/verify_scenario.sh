#!/usr/bin/env bash
# Verify ONE scenario: run this checkout's backend locally against the lab cluster and
# moto, apply the scenario, wait for its expected finding, clean up, and confirm the
# lab is back at its baseline. Nothing is deployed to the lab.
#
# Usage: verify_scenario.sh <host> <scenario-id>
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-pi}"
ID="${2:-}"
PORT="${EKSPLAIN_SCENARIO_PORT:-8010}"

if [[ -z "${ID}" || "${ID}" == */* || ! -f "${ROOT_DIR}/scenarios/${ID}/expected.json" || "${ID}" == _* ]]; then
  echo "usage: make scenario ID=<id> LIVE=1, where <id> is one of:" >&2
  ls "${ROOT_DIR}/scenarios" | grep -v '^_' >&2
  exit 2
fi

echo "[scenario] pre-flight"
bash "${ROOT_DIR}/deploy/env_status.sh" "${VM_HOST}"

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/eksplain-config}"
VM_IP=$(ssh -G "${VM_HOST}" | awk '/^hostname /{print $2}')
export EKSPLAIN_AWS_ENDPOINT_URL="http://${VM_IP}:5005"
export AWS_ACCESS_KEY_ID=eksplain AWS_SECRET_ACCESS_KEY=eksplain AWS_DEFAULT_REGION=us-east-1

if curl -s --max-time 2 "http://127.0.0.1:${PORT}/" >/dev/null; then
  echo "[scenario] port ${PORT} is already in use; set EKSPLAIN_SCENARIO_PORT" >&2
  exit 1
fi

BACKEND_LOG="$(mktemp -t eksplain-scenario-XXXXXX)"
BACKEND_PID=""
APPLIED=0
finish() {
  local code=$?
  trap - EXIT
  if [[ -n "${BACKEND_PID}" ]]; then
    kill "${BACKEND_PID}" 2>/dev/null || true
    wait "${BACKEND_PID}" 2>/dev/null || true
  fi
  if [[ "${APPLIED}" -eq 1 ]]; then
    bash "${ROOT_DIR}/deploy/scenarios_apply.sh" clean "${ID}" || code=1
    if bash "${ROOT_DIR}/deploy/lab_baseline.sh"; then
      echo "[scenario] baseline restored"
    else
      echo "[scenario] BASELINE NOT RESTORED: tell the owner before running anything else" >&2
      code=1
    fi
  fi
  echo "[scenario] backend log: ${BACKEND_LOG}"
  if [[ "${code}" -eq 0 ]]; then echo "[scenario] ${ID} PASS"; else echo "[scenario] ${ID} FAIL" >&2; fi
  exit "${code}"
}
trap finish EXIT

(
  cd "${ROOT_DIR}/backend"
  exec .venv/bin/python -m uvicorn eksplain.main:app --app-dir src --host 127.0.0.1 --port "${PORT}"
) >"${BACKEND_LOG}" 2>&1 &
BACKEND_PID=$!
for _ in $(seq 1 60); do
  kill -0 "${BACKEND_PID}" 2>/dev/null || { cat "${BACKEND_LOG}" >&2; exit 1; }
  curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null

APPLIED=1
bash "${ROOT_DIR}/deploy/scenarios_apply.sh" apply "${ID}"
cd "${ROOT_DIR}/backend"
EKSPLAIN_API_BASE_URL="http://127.0.0.1:${PORT}" EKSPLAIN_E2E_SCENARIO="${ID}" \
  .venv/bin/python ../tests/e2e/check_scenarios.py
