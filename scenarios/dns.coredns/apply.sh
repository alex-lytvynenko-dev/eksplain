#!/usr/bin/env bash
# Scenario for check dns.coredns: temporarily scale the real kube-system/coredns
# Deployment to 0 replicas so availableReplicas==0. This is a cluster-wide system
# component (not something modelable in an isolated test namespace), so unlike every
# other scenario this mutates shared cluster state — cleanup.sh restores it.
#
# Capture the current replica count first so cleanup can restore the exact value
# (fixed tmp path: only one scenario run happens at a time, per the task spec).
set -euo pipefail

REPLICAS_FILE="/tmp/eksplain-coredns-original-replicas"

current_replicas="$(kubectl -n kube-system get deployment coredns -o jsonpath='{.spec.replicas}')"
echo "${current_replicas}" > "${REPLICAS_FILE}"
echo "[dns.coredns] captured original coredns replica count: ${current_replicas} (${REPLICAS_FILE})"

echo "[dns.coredns] scaling kube-system/coredns to 0 replicas"
kubectl -n kube-system scale deployment coredns --replicas=0
