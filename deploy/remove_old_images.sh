#!/usr/bin/env bash
# Removes the eksplain images of earlier deploys from docker and from k3s's containerd.
# `make deploy` runs it after the new pod is up.
#
# The host also runs services that are not part of eksplain, so images are removed one by
# one, by their exact eksplain name. Never use a host-wide cleanup command here.
#
# A failure only prints a warning: the new version is already live at this point.
#
# Usage: deploy/remove_old_images.sh <vm_host> <tag to keep>
set -euo pipefail

VM_HOST="${1:?usage: remove_old_images.sh <vm_host> <tag to keep>}"
KEEP_TAG="${2:?usage: remove_old_images.sh <vm_host> <tag to keep>}"

# remove_old <name prefix> <list command> <remove command>
remove_old() {
  local prefix="$1" list_command="$2" remove_command="$3" images image
  if ! images="$(ssh -n "${VM_HOST}" "${list_command}")"; then
    echo "[remove_old_images] WARNING: could not list images with: ${list_command}" >&2
    return 0
  fi
  if ! grep -qxF "${prefix}${KEEP_TAG}" <<<"${images}"; then
    echo "[remove_old_images] WARNING: ${prefix}${KEEP_TAG} not found, removing nothing" >&2
    return 0
  fi
  while read -r image; do
    [[ "${image}" =~ ^"${prefix}"[A-Za-z0-9_.-]+$ ]] || continue
    [[ "${image}" != "${prefix}${KEEP_TAG}" ]] || continue
    echo "[remove_old_images] removing ${image}"
    ssh -n "${VM_HOST}" "${remove_command} ${image}" ||
      echo "[remove_old_images] WARNING: could not remove ${image}" >&2
  done <<<"${images}"
}

remove_old "eksplain:" \
  "docker image ls --format '{{.Repository}}:{{.Tag}}' eksplain" "docker image rm"
# crictl, not ctr: ctr removes only the name and leaves the image data behind.
remove_old "docker.io/library/eksplain:" "sudo k3s ctr images ls -q" "sudo k3s crictl rmi"
