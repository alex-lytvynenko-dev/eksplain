#!/usr/bin/env bash
set -euo pipefail
VM_HOST="${1:-server}"
VM_IP=$(ssh -G "$VM_HOST" | awk '/^hostname /{print $2}')

mkdir -p "$HOME/.kube"
ssh "$VM_HOST" 'sudo cat /etc/rancher/k3s/k3s.yaml' > /tmp/eksplain-k3s.yaml
sed "s#https://127.0.0.1:6443#https://${VM_IP}:6443#" /tmp/eksplain-k3s.yaml > "$HOME/.kube/eksplain-config"
rm -f /tmp/eksplain-k3s.yaml
chmod 600 "$HOME/.kube/eksplain-config"
echo "kubeconfig written to $HOME/.kube/eksplain-config (server=https://${VM_IP}:6443)"
