#!/usr/bin/env bash
# Scenario for check eks.nodegroup: relabel the k3s node's
# eks.amazonaws.com/nodegroup value to a name that does not match any nodegroup EKS
# actually reports (ng-ghost-nonexistent), so eks.nodegroup's node-label-vs-real-
# nodegroups cross-check fires. The node name is discovered dynamically (never
# hardcoded) and its current label value is captured first so cleanup.sh can
# restore it exactly.
set -euo pipefail

CAPTURE_FILE="/tmp/eksplain-nodegroup-label-original"

node_name="$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')"
original_label="$(kubectl get node "${node_name}" \
  -o jsonpath='{.metadata.labels.eks\.amazonaws\.com/nodegroup}')"
printf '%s\n%s\n' "${node_name}" "${original_label}" > "${CAPTURE_FILE}"
echo "[eks.nodegroup] captured node=${node_name} original nodegroup label=${original_label} (${CAPTURE_FILE})"

echo "[eks.nodegroup] relabeling node ${node_name} to eks.amazonaws.com/nodegroup=ng-ghost-nonexistent"
kubectl label node "${node_name}" eks.amazonaws.com/nodegroup=ng-ghost-nonexistent --overwrite
