#!/usr/bin/env bash
# The webhook configuration is cluster-scoped: deleting the namespace leaves it behind.
set -euo pipefail
kubectl delete validatingwebhookconfiguration eksplain-scenario-webhook --ignore-not-found
