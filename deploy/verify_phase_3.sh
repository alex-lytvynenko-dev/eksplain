#!/usr/bin/env bash
# Phase 3a acceptance gate: start the backend for real against the VM cluster +
# moto, apply every scenario (Phase 2's 3 + Phase 3a's new ones + the clean
# baseline), run the e2e check_scenarios.py script against the running backend
# (which also asserts the clean-baseline false-positive guard), then tear
# everything down — including scaling kube-system/coredns back up and confirming
# it's Available again (dns.coredns's cleanup.sh does this; this script just always
# runs `scenarios clean` in its EXIT trap so that happens even on failure).
#
# Mirrors deploy/verify_phase_2.sh's structure/pattern exactly.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-server}"

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/kdiag-config}"

echo "[verify-phase-3] resolving VM IP"
VM_IP=$(ssh -G "${VM_HOST}" | awk '/^hostname /{print $2}')
echo "[verify-phase-3] VM_IP=${VM_IP}"

export KDIAG_AWS_ENDPOINT_URL="http://${VM_IP}:5005"
export AWS_ACCESS_KEY_ID=kdiag
export AWS_SECRET_ACCESS_KEY=kdiag
export AWS_DEFAULT_REGION=us-east-1

BACKEND_LOG="$(mktemp -t kdiag-backend-XXXXXX.log)"
BACKEND_PID=""

cleanup() {
  echo "[verify-phase-3] cleaning up"
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-phase-3] stopping backend (pid ${BACKEND_PID})"
    kill "${BACKEND_PID}" 2>/dev/null || true
    wait "${BACKEND_PID}" 2>/dev/null || true
  fi
  echo "[verify-phase-3] cleaning up scenarios (incl. restoring coredns)"
  bash "${ROOT_DIR}/deploy/scenarios_apply.sh" clean || true
  echo "[verify-phase-3] backend log: ${BACKEND_LOG}"
}
trap cleanup EXIT

echo "[verify-phase-3] starting backend (log: ${BACKEND_LOG})"
(
  cd "${ROOT_DIR}/backend"
  exec uv run uvicorn kdiag.main:app --host 0.0.0.0 --port 8000
) >"${BACKEND_LOG}" 2>&1 &
BACKEND_PID=$!

echo "[verify-phase-3] waiting for /api/health (pid ${BACKEND_PID})"
HEALTH_OK=0
for _ in $(seq 1 60); do
  if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-phase-3] backend process exited early, see ${BACKEND_LOG}" >&2
    cat "${BACKEND_LOG}" >&2
    exit 1
  fi
  if curl -fsS "http://localhost:8000/api/health" >/dev/null 2>&1; then
    HEALTH_OK=1
    break
  fi
  sleep 1
done
if [[ "${HEALTH_OK}" -ne 1 ]]; then
  echo "[verify-phase-3] backend never became healthy, see ${BACKEND_LOG}" >&2
  cat "${BACKEND_LOG}" >&2
  exit 1
fi
echo "[verify-phase-3] backend healthy"
curl -fsS "http://localhost:8000/api/health" | tee /tmp/kdiag_health.json
echo

echo "[verify-phase-3] applying scenarios"
bash "${ROOT_DIR}/deploy/scenarios_apply.sh" apply

echo "[verify-phase-3] running check_scenarios.py against the running backend"
set +e
(cd "${ROOT_DIR}/backend" && uv run python "${ROOT_DIR}/tests/e2e/check_scenarios.py")
E2E_EXIT_CODE=$?
set -e

if [[ "${E2E_EXIT_CODE}" -eq 0 ]]; then
  echo "[verify-phase-3] PASS"
else
  echo "[verify-phase-3] FAIL (check_scenarios.py exit code ${E2E_EXIT_CODE})" >&2
fi

exit "${E2E_EXIT_CODE}"
