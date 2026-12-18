#!/usr/bin/env bash
# Phase 5 build pipeline (DECISIONS D2/D3/D17):
#   1. `npm run build` in frontend/ on the Mac -> frontend/dist/
#   2. rsync backend/, frontend/dist/ (as frontend-dist/), deploy/, Dockerfile.backend
#      to a dedicated staging dir on the VM (~/kdiag-build/), self-contained so the
#      Docker build context is reproducible and independent of any other checkout.
#   3. `docker build` on the VM (never on the Mac).
#   4. `docker image prune -f` + remove the previous `kdiag:local` image tag before
#      building the new one, so repeated rebuilds don't accumulate dangling layers
#      against the VM's disk budget (DECISIONS D11).
#   5. `docker save | sudo k3s ctr images import -` to get the image into k3s's own
#      containerd image store (no registry, per D2) + verify with
#      `sudo k3s ctr images ls` that it's actually present, rather than assuming the
#      import succeeded.
#
# Usage: deploy/build_and_import.sh [vm_host]   (default: server)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_HOST="${1:-server}"
IMAGE_TAG="kdiag:local"
BUILD_DIR="kdiag-build"

echo "[build_and_import] building frontend on the Mac"
(cd "${ROOT_DIR}/frontend" && npm install && npm run build)

if [[ ! -f "${ROOT_DIR}/frontend/dist/index.html" ]]; then
  echo "[build_and_import] frontend/dist/index.html missing after npm run build" >&2
  exit 1
fi

echo "[build_and_import] disk usage on VM before build"
ssh "${VM_HOST}" "df -h /"

echo "[build_and_import] staging build context on VM (~/${BUILD_DIR}/)"
ssh "${VM_HOST}" "mkdir -p ~/${BUILD_DIR}"
rsync -az --delete "${ROOT_DIR}/backend/" "${VM_HOST}:~/${BUILD_DIR}/backend/" \
  --exclude ".venv" --exclude "__pycache__" --exclude ".pytest_cache" \
  --exclude ".mypy_cache" --exclude ".ruff_cache"
rsync -az --delete "${ROOT_DIR}/frontend/dist/" "${VM_HOST}:~/${BUILD_DIR}/frontend-dist/"
rsync -az --delete "${ROOT_DIR}/deploy/" "${VM_HOST}:~/${BUILD_DIR}/deploy/"
rsync -az "${ROOT_DIR}/Dockerfile.backend" "${VM_HOST}:~/${BUILD_DIR}/Dockerfile.backend"

echo "[build_and_import] removing any previous ${IMAGE_TAG} image tag + pruning before rebuild"
ssh "${VM_HOST}" "docker rmi -f ${IMAGE_TAG} >/dev/null 2>&1 || true; docker image prune -f"

echo "[build_and_import] building ${IMAGE_TAG} on the VM"
ssh "${VM_HOST}" "cd ~/${BUILD_DIR} && docker build -f Dockerfile.backend -t ${IMAGE_TAG} ."

echo "[build_and_import] pruning dangling layers after build"
ssh "${VM_HOST}" "docker image prune -f"

echo "[build_and_import] importing ${IMAGE_TAG} into k3s's containerd image store"
ssh "${VM_HOST}" "docker save ${IMAGE_TAG} | sudo k3s ctr images import -"

echo "[build_and_import] verifying ${IMAGE_TAG} is present in k3s's containerd image store"
IMPORTED="$(ssh "${VM_HOST}" "sudo k3s ctr images ls -q" | grep -F "docker.io/library/${IMAGE_TAG}" || true)"
if [[ -z "${IMPORTED}" ]]; then
  # k3s ctr may report the tag without the docker.io/library/ prefix expansion
  # depending on how docker tagged it locally; fall back to a plain name match.
  IMPORTED="$(ssh "${VM_HOST}" "sudo k3s ctr images ls -q" | grep -F "${IMAGE_TAG}" || true)"
fi
if [[ -z "${IMPORTED}" ]]; then
  echo "[build_and_import] FAILED: ${IMAGE_TAG} not found in 'sudo k3s ctr images ls' after import" >&2
  ssh "${VM_HOST}" "sudo k3s ctr images ls" >&2
  exit 1
fi
echo "[build_and_import] confirmed present: ${IMPORTED}"

echo "[build_and_import] disk usage on VM after build"
ssh "${VM_HOST}" "df -h /"

echo "[build_and_import] done"
