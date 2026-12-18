#!/usr/bin/env bash
# Idempotent: label the k3s node like an EKS worker node, and apply baseline
# mock EKS objects (aws-auth, aws-node DaemonSet, StorageClasses, Karpenter CRDs).
set -euo pipefail

KCTL="sudo k3s kubectl"

NODE=$($KCTL get nodes -o jsonpath='{.items[0].metadata.name}')

$KCTL label node "$NODE" \
  eks.amazonaws.com/nodegroup=ng-standard-1 \
  node.kubernetes.io/instance-type=m5.large \
  topology.kubernetes.io/zone=us-east-1a \
  eks.amazonaws.com/capacityType=ON_DEMAND \
  --overwrite

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
$KCTL apply -f "$DIR/eks_mock_objects.yaml"

echo "== k3s_labels: done, node=$NODE =="
