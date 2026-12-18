#!/usr/bin/env bash
# Phase 5 acceptance gate (SPEC §6 Phase 5), run from the Mac:
#   - `make deploy` succeeds (build on VM, import into k3s, helm upgrade --install)
#   - kdiag pod reaches Ready
#   - dashboard reachable from the Mac at http://<VM_IP>:<NodePort> (root path
#     serves the SPA's index.html; /api/health responds through the same origin)
#   - tests/e2e/check_scenarios.py passes against the IN-CLUSTER backend (full
#     scenario sweep via deploy/scenarios_apply.sh, same as Phase 3's gate, just
#     pointed at the NodePort URL instead of localhost:8000 via KDIAG_API_BASE_URL,
#     which check_scenarios.py already supports)
#   - a crashloop/oomkilled finding's evidence.log_excerpt is actually populated
#     in-cluster (confirms the `pods/log` RBAC grant from DECISIONS D9 works under
#     the real ServiceAccount token, not just on the Mac's admin kubeconfig)
#   - `kubectl auth can-i --as=system:serviceaccount:kdiag:kdiag delete pods -A`
#     returns exactly "no"
#   - scenarios cleaned up afterward
#
# Usage: deploy/verify_phase_5.sh [vm_host]   (default: server)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-server}"
NAMESPACE="kdiag"
NODE_PORT="30080"

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/kdiag-config}"

echo "[verify-phase-5] resolving VM IP"
VM_IP=$(ssh -G "${VM_HOST}" | awk '/^hostname /{print $2}')
BASE_URL="http://${VM_IP}:${NODE_PORT}"
echo "[verify-phase-5] VM_IP=${VM_IP} BASE_URL=${BASE_URL}"

echo "[verify-phase-5] VM resources before deploy"
ssh "${VM_HOST}" "free -m; df -h /"

SCENARIOS_APPLIED=0
cleanup() {
  if [[ "${SCENARIOS_APPLIED}" -eq 1 ]]; then
    echo "[verify-phase-5] cleaning up scenarios"
    bash "${ROOT_DIR}/deploy/scenarios_apply.sh" clean || true
  fi
  echo "[verify-phase-5] VM resources after run"
  ssh "${VM_HOST}" "free -m; df -h /" || true
}
trap cleanup EXIT

echo "[verify-phase-5] step 1/6: make deploy"
(cd "${ROOT_DIR}" && make deploy)

echo "[verify-phase-5] step 2/6: kdiag pod reaches Ready"
kubectl -n "${NAMESPACE}" rollout status deployment/kdiag --timeout=180s
kubectl -n "${NAMESPACE}" get pods -o wide
READY_COUNT="$(kubectl -n "${NAMESPACE}" get pods -l app.kubernetes.io/name=kdiag \
  -o jsonpath='{.items[*].status.containerStatuses[0].ready}' | tr ' ' '\n' | grep -c true || true)"
if [[ "${READY_COUNT}" -lt 1 ]]; then
  echo "[verify-phase-5] FAILED: no kdiag pod reports ready=true" >&2
  exit 1
fi
echo "[verify-phase-5] kdiag pod Ready confirmed"

echo "[verify-phase-5] step 3/6: dashboard reachable from the Mac at ${BASE_URL}"
ROOT_BODY="$(curl -fsS "${BASE_URL}/")"
if ! grep -qi "<html" <<<"${ROOT_BODY}"; then
  echo "[verify-phase-5] FAILED: ${BASE_URL}/ did not return the SPA's index.html" >&2
  echo "${ROOT_BODY}" >&2
  exit 1
fi
echo "[verify-phase-5] GET / returned the SPA's index.html"

HEALTH_BODY="$(curl -fsS "${BASE_URL}/api/health")"
echo "[verify-phase-5] GET /api/health -> ${HEALTH_BODY}"
echo "${HEALTH_BODY}" | python3 -c "
import json, sys
d = json.load(sys.stdin)
assert d.get('status') == 'ok', d
assert d.get('k8s_reachable') is True, d
assert d.get('aws_reachable') is True, d
"
echo "[verify-phase-5] /api/health reachable through the same origin, k8s + aws both reachable"

echo "[verify-phase-5] step 4/6: applying all scenarios + running tests/e2e/check_scenarios.py in-cluster"
bash "${ROOT_DIR}/deploy/scenarios_apply.sh" apply
SCENARIOS_APPLIED=1

(
  cd "${ROOT_DIR}/backend"
  KDIAG_API_BASE_URL="${BASE_URL}" uv run python ../tests/e2e/check_scenarios.py
)
echo "[verify-phase-5] check_scenarios.py PASSED against the in-cluster deployment"

echo "[verify-phase-5] step 4b/6: verifying pods/log RBAC works in-cluster (log_excerpt populated)"
CRASHLOOP_JSON="$(curl -fsS "${BASE_URL}/api/findings?check_id=pod.crashloop&limit=10")"
echo "${CRASHLOOP_JSON}" | python3 -c "
import json, sys
d = json.load(sys.stdin)
items = d.get('items', [])
assert items, 'no pod.crashloop findings returned'
populated = [f for f in items if f.get('evidence', {}).get('log_excerpt')]
assert populated, f'no pod.crashloop finding has a populated evidence.log_excerpt: {items}'
print(f'[verify-phase-5] {len(populated)}/{len(items)} pod.crashloop finding(s) have a populated log_excerpt')
"

echo "[verify-phase-5] step 5/6: RBAC can-i check (must be read-only)"
CAN_I_DELETE="$(kubectl auth can-i --as=system:serviceaccount:${NAMESPACE}:${NAMESPACE} delete pods -A 2>&1 || true)"
echo "[verify-phase-5] kubectl auth can-i --as=system:serviceaccount:${NAMESPACE}:${NAMESPACE} delete pods -A -> '${CAN_I_DELETE}'"
if [[ "${CAN_I_DELETE}" != "no" ]]; then
  echo "[verify-phase-5] FAILED: expected 'no', got '${CAN_I_DELETE}'" >&2
  exit 1
fi

# Sanity-check the positive side too (read verbs must actually work, not just the
# negative write-verb check) — get/list/watch on a representative resource, plus
# pods/log specifically (DECISIONS D9).
for check in "get pods" "list pods" "watch pods" "get pods/log"; do
  result="$(kubectl auth can-i --as=system:serviceaccount:${NAMESPACE}:${NAMESPACE} ${check} -A 2>&1 || true)"
  echo "[verify-phase-5] can-i ${check} -A -> ${result}"
  if [[ "${result}" != "yes" ]]; then
    echo "[verify-phase-5] FAILED: expected 'yes' for '${check}', got '${result}'" >&2
    exit 1
  fi
done

echo "[verify-phase-5] step 6/6: cleanup (handled by EXIT trap)"

echo "[verify-phase-5] PASS"
