#!/usr/bin/env bash
# pvc.unbound's StorageClass (kdiag-broken-immediate) is cluster-scoped, so deleting
# the kdiag-scenario-pvc-unbound namespace alone (the default cleanup behaviour)
# would leave it behind. Delete it explicitly here; idempotent via --ignore-not-found.
set -euo pipefail
kubectl delete storageclass kdiag-broken-immediate --ignore-not-found
