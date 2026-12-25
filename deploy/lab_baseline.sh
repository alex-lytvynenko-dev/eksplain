#!/usr/bin/env bash
# Read-only: is the lab cluster in its clean baseline state, with no scenario applied?
# Prints one line per problem and exits 1 if there is any. scenarios_apply.sh runs this
# before every apply, so a leftover broken state is never saved as the original.
set -euo pipefail

export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/eksplain-config}"
k() { kubectl --request-timeout=10s "$@"; }
problems=0
problem() { echo "[baseline] $*"; problems=1; }

if ! namespaces="$(k get namespaces -o name 2>&1)"; then
  echo "[baseline] cluster unreachable: ${namespaces}"
  exit 1
fi

leftover="$(sed -n 's#^namespace/\(eksplain-scenario-.*\)$#\1#p' <<<"${namespaces}" | tr '\n' ' ')"
[[ -z "${leftover}" ]] || problem "scenario namespaces still present: ${leftover}"

coredns="$(k -n kube-system get deployment coredns -o jsonpath='{.status.availableReplicas}' 2>/dev/null || true)"
[[ "${coredns:-0}" -ge 1 ]] || problem "CoreDNS has no available replica"

roles="$(k -n kube-system get configmap aws-auth -o jsonpath='{.data.mapRoles}' 2>/dev/null || true)"
[[ "${roles}" == *eksplain-demo-nodegroup-role* ]] || problem "aws-auth does not map the node group role"

nodegroup="$(k get nodes -o jsonpath='{.items[0].metadata.labels.eks\.amazonaws\.com/nodegroup}' 2>/dev/null || true)"
[[ -n "${nodegroup}" && "${nodegroup}" != "ng-ghost-nonexistent" ]] || problem "node group label is '${nodegroup}'"

exit "${problems}"
