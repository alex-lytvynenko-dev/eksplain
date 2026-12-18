#!/usr/bin/env bash
# Phase 4 acceptance gate: start the backend for real against the VM cluster +
# moto, apply a SUBSET of scenarios, trigger a scan, run `npx playwright test`
# from frontend/ (which starts its own Vite dev server via playwright.config.ts's
# webServer block), then tear everything down.
#
# Scenario subset chosen (see PROGRESS.md Phase 1-3 notes on convergence timing):
#   - svc.noendpoints      — a Service object with zero matching pods; the
#                            Endpoints object is empty the instant it's created, no
#                            wait needed.
#   - workload.noresources — a static property of the Deployment's pod template
#                            spec, true the instant it's applied, no wait needed.
#   - eks.irsa             — expectation-only: `default/bad-irsa-sa` is part of the
#                            permanent mock-environment baseline (seeded once in
#                            Phase 1, see docs/checks.md), already present before
#                            this script runs anything. Zero wait, nothing to apply.
# Deliberately NOT used here: pod.crashloop, pod.oomkilled, pod.probes — these need
# several kubelet restart-backoff cycles (observed up to ~5 minutes, see
# PROGRESS.md) to converge, which would make every `make verify-phase-4` run slow
# for no benefit to what this gate needs to prove (SPEC Phase 4 gate only requires
# *a* finding of each kind the dashboard renders, not full coverage of all 19
# checks — that's deploy/verify_phase_3.sh's job via check_scenarios.py).
#
# This script applies the two manifest.yaml files directly (not via
# deploy/scenarios_apply.sh, which applies *every* scenario and is tuned for the
# full Phase 3 suite) so only this deliberately small, fast-converging subset is
# touched. Cleanup still sweeps every kdiag-scenario-* namespace (idempotent,
# matches deploy/scenarios_apply.sh's own clean behaviour) so a partial run never
# leaves stray namespaces behind.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-server}"

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/kdiag-config}"

SCENARIO_SUBSET=(
  "svc.noendpoints"
  "workload.noresources"
)

echo "[verify-phase-4] resolving VM IP"
VM_IP=$(ssh -G "${VM_HOST}" | awk '/^hostname /{print $2}')
echo "[verify-phase-4] VM_IP=${VM_IP}"

export KDIAG_AWS_ENDPOINT_URL="http://${VM_IP}:5005"
export AWS_ACCESS_KEY_ID=kdiag
export AWS_SECRET_ACCESS_KEY=kdiag
export AWS_DEFAULT_REGION=us-east-1

BACKEND_LOG="$(mktemp -t kdiag-backend-XXXXXX.log)"
BACKEND_PID=""

cleanup() {
  echo "[verify-phase-4] cleaning up"
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-phase-4] stopping backend (pid ${BACKEND_PID})"
    kill "${BACKEND_PID}" 2>/dev/null || true
    wait "${BACKEND_PID}" 2>/dev/null || true
  fi

  echo "[verify-phase-4] deleting all kdiag-scenario-* namespaces (idempotent)"
  ns_list="$(kubectl get namespaces -o name 2>/dev/null \
    | sed -n 's#^namespace/\(kdiag-scenario-.*\)$#\1#p' || true)"
  if [[ -z "${ns_list}" ]]; then
    echo "[verify-phase-4] no kdiag-scenario-* namespaces found, nothing to do"
  else
    pids=""
    while IFS= read -r ns; do
      [[ -z "${ns}" ]] && continue
      echo "[verify-phase-4] deleting namespace ${ns} (backgrounded)"
      kubectl delete namespace "${ns}" --ignore-not-found --wait=true &
      pids="${pids} $!"
    done <<< "${ns_list}"
    wait ${pids}
  fi

  remaining="$(kubectl get namespaces -o name 2>/dev/null | grep '^namespace/kdiag-scenario-' || true)"
  if [[ -n "${remaining}" ]]; then
    echo "[verify-phase-4] WARNING: scenario namespaces still present after cleanup:" >&2
    echo "${remaining}" >&2
  else
    echo "[verify-phase-4] confirmed no leftover kdiag-scenario-* namespaces"
  fi

  echo "[verify-phase-4] backend log: ${BACKEND_LOG}"
}
trap cleanup EXIT

echo "[verify-phase-4] starting backend (log: ${BACKEND_LOG})"
(
  cd "${ROOT_DIR}/backend"
  exec uv run uvicorn kdiag.main:app --host 0.0.0.0 --port 8000
) >"${BACKEND_LOG}" 2>&1 &
BACKEND_PID=$!

echo "[verify-phase-4] waiting for /api/health (pid ${BACKEND_PID})"
HEALTH_OK=0
for _ in $(seq 1 60); do
  if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    echo "[verify-phase-4] backend process exited early, see ${BACKEND_LOG}" >&2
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
  echo "[verify-phase-4] backend never became healthy, see ${BACKEND_LOG}" >&2
  cat "${BACKEND_LOG}" >&2
  exit 1
fi
echo "[verify-phase-4] backend healthy"

echo "[verify-phase-4] applying scenario subset: ${SCENARIO_SUBSET[*]}"
for scenario_id in "${SCENARIO_SUBSET[@]}"; do
  manifest="${ROOT_DIR}/scenarios/${scenario_id}/manifest.yaml"
  echo "[verify-phase-4] applying ${scenario_id}"
  kubectl apply -f "${manifest}"
done
echo "[verify-phase-4] eks.irsa is expectation-only (permanent mock-env baseline), nothing to apply"

echo "[verify-phase-4] triggering a scan and waiting for it to finish"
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
  echo "[verify-phase-4] scan never finished" >&2
  exit 1
fi
echo "[verify-phase-4] scan finished"
curl -fsS "http://localhost:8000/api/findings?limit=1000" \
  | python3 -c 'import json, sys; d = json.load(sys.stdin); print("[verify-phase-4] " + str(d["total"]) + " findings present")'

echo "[verify-phase-4] running npx playwright test (starts its own Vite dev server)"
set +e
(cd "${ROOT_DIR}/frontend" && npx playwright test)
PW_EXIT_CODE=$?
set -e

if [[ "${PW_EXIT_CODE}" -eq 0 ]]; then
  echo "[verify-phase-4] PASS"
else
  echo "[verify-phase-4] FAIL (playwright exit code ${PW_EXIT_CODE})" >&2
fi

exit "${PW_EXIT_CODE}"
