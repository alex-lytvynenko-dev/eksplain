#!/usr/bin/env bash
# pvc.unbound's StorageClass (eksplain-broken-immediate) is cluster-scoped, so deleting
# the eksplain-scenario-pvc-unbound namespace alone (the default cleanup behaviour)
# would leave it behind. Delete it explicitly here; idempotent via --ignore-not-found.
set -euo pipefail
kubectl delete storageclass eksplain-broken-immediate --ignore-not-found
