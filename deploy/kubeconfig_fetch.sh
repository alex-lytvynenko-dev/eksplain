#!/usr/bin/env bash
set -euo pipefail
VM_HOST="${1:-server}"
VM_IP=$(ssh -G "$VM_HOST" | awk '/^hostname /{print $2}')

mkdir -p "$HOME/.kube"
ssh "$VM_HOST" 'sudo cat /etc/rancher/k3s/k3s.yaml' > /tmp/kdiag-k3s.yaml
sed "s#https://127.0.0.1:6443#https://${VM_IP}:6443#" /tmp/kdiag-k3s.yaml > "$HOME/.kube/kdiag-config"
rm -f /tmp/kdiag-k3s.yaml
chmod 600 "$HOME/.kube/kdiag-config"
echo "kubeconfig written to $HOME/.kube/kdiag-config (server=https://${VM_IP}:6443)"
