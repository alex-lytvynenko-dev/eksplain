#!/usr/bin/env bash
# Dashboard verification: start the backend for real against the VM cluster +
# moto, apply a SUBSET of scenarios, trigger a scan, run `npx playwright test`
# from frontend/ (which starts its own Vite dev server via playwright.config.ts's
# webServer block), then tear everything down.
#
# Scenario subset chosen:
#   - svc.noendpoints      — a Service object with zero matching pods; the
#                            Endpoints object is empty the instant it's created; the
#                            grace period for new Services is turned off below.
#   - workload.noresources — a static property of the Deployment's pod template
#                            spec, true the instant it's applied, no wait needed.
#   - eks.irsa             — expectation-only: `default/bad-irsa-sa` is part of the
#                            permanent mock-environment baseline (seeded once during
#                            provisioning, see docs/checks.md), already present before
#                            this script runs anything. Zero wait, nothing to apply.
# Deliberately NOT used here: pod.crashloop, pod.oomkilled, pod.probes — these need
# several kubelet restart-backoff cycles (observed up to ~5 minutes) to converge, which would make every `make verify-ui` run slow
# for no benefit to what this gate needs to prove (it only needs
# *a* finding of each kind the dashboard renders, not full coverage of all 19
# checks — that's deploy/verify_checks.sh's job via check_scenarios.py).
#
# This script applies the two manifest.yaml files directly (not via
# deploy/scenarios_apply.sh, which applies *every* scenario and is tuned for the
# full check suite) so only this deliberately small, fast-converging subset is
# touched. Cleanup still sweeps every eksplain-scenario-* namespace (idempotent,
# matches deploy/scenarios_apply.sh's own clean behaviour) so a partial run never
# leaves stray namespaces behind.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-pi}"

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/eksplain-config}"

SCENARIO_SUBSET=(
  "svc.noendpoints"
  "workload.noresources"
)

bash "${ROOT_DIR}/deploy/lab_baseline.sh"

echo "[verify-ui] resolving VM IP"
VM_IP=$(ssh -G "${VM_HOST}" | awk '/^hostname /{print $2}')
echo "[verify-ui] VM_IP=${VM_IP}"

export EKSPLAIN_AWS_ENDPOINT_URL="http://${VM_IP}:5005"
export AWS_ACCESS_KEY_ID=eksplain
export AWS_SECRET_ACCESS_KEY=eksplain
export AWS_DEFAULT_REGION=us-east-1
# The scenarios are scanned right after they are applied, and a Service is only
# reported once it is older than this.
export EKSPLAIN_SVC_GRACE_PERIOD_S=0

BACKEND_LOG="$(mktemp -t eksplain-backend-XXXXXX.log)"
BACKEND_PID=""

cleanup() {
  echo "[verify-ui] cleaning up"
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-ui] stopping backend (pid ${BACKEND_PID})"
    kill "${BACKEND_PID}" 2>/dev/null || true
    wait "${BACKEND_PID}" 2>/dev/null || true
  fi

  echo "[verify-ui] deleting all eksplain-scenario-* namespaces (idempotent)"
  ns_list="$(kubectl get namespaces -o name 2>/dev/null \
    | sed -n 's#^namespace/\(eksplain-scenario-.*\)$#\1#p' || true)"
  if [[ -z "${ns_list}" ]]; then
    echo "[verify-ui] no eksplain-scenario-* namespaces found, nothing to do"
  else
    pids=""
    while IFS= read -r ns; do
      [[ -z "${ns}" ]] && continue
      echo "[verify-ui] deleting namespace ${ns} (backgrounded)"
      kubectl delete namespace "${ns}" --ignore-not-found --wait=true &
      pids="${pids} $!"
    done <<< "${ns_list}"
    wait ${pids}
  fi

  remaining="$(kubectl get namespaces -o name 2>/dev/null | grep '^namespace/eksplain-scenario-' || true)"
  if [[ -n "${remaining}" ]]; then
    echo "[verify-ui] WARNING: scenario namespaces still present after cleanup:" >&2
    echo "${remaining}" >&2
  else
    echo "[verify-ui] confirmed no leftover eksplain-scenario-* namespaces"
  fi

  echo "[verify-ui] backend log: ${BACKEND_LOG}"
}
trap cleanup EXIT

echo "[verify-ui] starting backend (log: ${BACKEND_LOG})"
(
  cd "${ROOT_DIR}/backend"
  exec uv run uvicorn eksplain.main:app --host 0.0.0.0 --port 8000
) >"${BACKEND_LOG}" 2>&1 &
BACKEND_PID=$!

echo "[verify-ui] waiting for /api/health (pid ${BACKEND_PID})"
HEALTH_OK=0
for _ in $(seq 1 60); do
  if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-ui] backend process exited early, see ${BACKEND_LOG}" >&2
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
  echo "[verify-ui] backend never became healthy, see ${BACKEND_LOG}" >&2
  cat "${BACKEND_LOG}" >&2
  exit 1
fi
echo "[verify-ui] backend healthy"

echo "[verify-ui] applying scenario subset: ${SCENARIO_SUBSET[*]}"
for scenario_id in "${SCENARIO_SUBSET[@]}"; do
  manifest="${ROOT_DIR}/scenarios/${scenario_id}/manifest.yaml"
  echo "[verify-ui] applying ${scenario_id}"
  kubectl apply -f "${manifest}"
done
echo "[verify-ui] eks.irsa is expectation-only (permanent mock-env baseline), nothing to apply"

echo "[verify-ui] triggering a scan and waiting for it to finish"
curl -fsS -X POST "http://localhost:8000/api/scan" >/dev/null
SCAN_DONE=0
for _ in $(seq 1 60); do
  state="$(curl -fsS "http://localhost:8000/api/scan/status" | python3 -c 'import json,sys; print(json.load(sys.stdin)["state"])')"
  if [[ "${state}" == "idle" ]]; then
    SCAN_DONE=1
    break
  fi
  sleep 1
done
if [[ "${SCAN_DONE}" -ne 1 ]]; then
  echo "[verify-ui] scan never finished" >&2
  exit 1
fi
echo "[verify-ui] scan finished"
curl -fsS "http://localhost:8000/api/findings?limit=1000" \
  | python3 -c 'import json, sys; d = json.load(sys.stdin); print("[verify-ui] " + str(d["total"]) + " findings present")'

echo "[verify-ui] running npx playwright test (starts its own Vite dev server)"
set +e
(cd "${ROOT_DIR}/frontend" && EKSPLAIN_E2E=lab npx playwright test)
PW_EXIT_CODE=$?
set -e

if [[ "${PW_EXIT_CODE}" -eq 0 ]]; then
  echo "[verify-ui] PASS"
else
  echo "[verify-ui] FAIL (playwright exit code ${PW_EXIT_CODE})" >&2
fi

exit "${PW_EXIT_CODE}"
