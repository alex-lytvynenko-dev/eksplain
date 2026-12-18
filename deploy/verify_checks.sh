#!/usr/bin/env bash
# Check verification: start the backend for real against the VM cluster +
# moto, apply every scenario (plus the clean
# baseline), run the e2e check_scenarios.py script against the running backend
# (which also asserts the clean-baseline false-positive guard), then tear
# everything down — including scaling kube-system/coredns back up and confirming
# it's Available again (dns.coredns's cleanup.sh does this; this script just always
# runs `scenarios clean` in its EXIT trap so that happens even on failure).
#
# Mirrors deploy/verify_backend.sh's structure/pattern exactly.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-server}"

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/eksplain-config}"

echo "[verify-checks] resolving VM IP"
VM_IP=$(ssh -G "${VM_HOST}" | awk '/^hostname /{print $2}')
echo "[verify-checks] VM_IP=${VM_IP}"

export EKSPLAIN_AWS_ENDPOINT_URL="http://${VM_IP}:5005"
export AWS_ACCESS_KEY_ID=eksplain
export AWS_SECRET_ACCESS_KEY=eksplain
export AWS_DEFAULT_REGION=us-east-1

BACKEND_LOG="$(mktemp -t eksplain-backend-XXXXXX.log)"
BACKEND_PID=""

cleanup() {
  echo "[verify-checks] cleaning up"
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-checks] stopping backend (pid ${BACKEND_PID})"
    kill "${BACKEND_PID}" 2>/dev/null || true
    wait "${BACKEND_PID}" 2>/dev/null || true
  fi
  echo "[verify-checks] cleaning up scenarios (incl. restoring coredns)"
  bash "${ROOT_DIR}/deploy/scenarios_apply.sh" clean || true
  echo "[verify-checks] backend log: ${BACKEND_LOG}"
}
trap cleanup EXIT

echo "[verify-checks] starting backend (log: ${BACKEND_LOG})"
(
  cd "${ROOT_DIR}/backend"
  exec uv run uvicorn eksplain.main:app --host 0.0.0.0 --port 8000
) >"${BACKEND_LOG}" 2>&1 &
BACKEND_PID=$!

echo "[verify-checks] waiting for /api/health (pid ${BACKEND_PID})"
HEALTH_OK=0
for _ in $(seq 1 60); do
  if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-checks] backend process exited early, see ${BACKEND_LOG}" >&2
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
  echo "[verify-checks] backend never became healthy, see ${BACKEND_LOG}" >&2
  cat "${BACKEND_LOG}" >&2
  exit 1
fi
echo "[verify-checks] backend healthy"
curl -fsS "http://localhost:8000/api/health" | tee /tmp/eksplain_health.json
echo

echo "[verify-checks] applying scenarios"
bash "${ROOT_DIR}/deploy/scenarios_apply.sh" apply

echo "[verify-checks] running check_scenarios.py against the running backend"
set +e
(cd "${ROOT_DIR}/backend" && uv run python "${ROOT_DIR}/tests/e2e/check_scenarios.py")
E2E_EXIT_CODE=$?
set -e

if [[ "${E2E_EXIT_CODE}" -eq 0 ]]; then
  echo "[verify-checks] PASS"
else
  echo "[verify-checks] FAIL (check_scenarios.py exit code ${E2E_EXIT_CODE})" >&2
fi

exit "${E2E_EXIT_CODE}"
