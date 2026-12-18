#!/usr/bin/env bash
set -euo pipefail
VM_HOST="${1:-server}"
export KUBECONFIG="$HOME/.kube/kdiag-config"
VM_IP=$(ssh -G "$VM_HOST" | awk '/^hostname /{print $2}')
export AWS_ACCESS_KEY_ID=kdiag
export AWS_SECRET_ACCESS_KEY=kdiag
ENDPOINT="http://${VM_IP}:5005"

echo "[gate] kubectl get nodes shows Ready node with EKS labels"
kubectl get nodes -o wide
kubectl get nodes -o json | jq -e '.items[0].status.conditions[] | select(.type=="Ready" and .status=="True")' >/dev/null
for label in "eks.amazonaws.com/nodegroup" "node.kubernetes.io/instance-type" "topology.kubernetes.io/zone" "eks.amazonaws.com/capacityType"; do
  kubectl get nodes -o json | jq -e --arg l "$label" '.items[0].metadata.labels[$l]' >/dev/null
done

echo "[gate] moto eks describe-cluster demo"
aws --endpoint-url "$ENDPOINT" --region us-east-1 eks describe-cluster --name demo > /tmp/kdiag_eks_describe.json
jq -e '.cluster.name == "demo"' /tmp/kdiag_eks_describe.json >/dev/null

echo "[gate] subnets present (3)"
aws --endpoint-url "$ENDPOINT" --region us-east-1 ec2 describe-subnets \
  --filters Name=tag:Name,Values=kdiag-subnet-a,kdiag-subnet-b,kdiag-subnet-c \
  > /tmp/kdiag_subnets.json
test "$(jq '.Subnets | length' /tmp/kdiag_subnets.json)" -eq 3

echo "[gate] IAM roles present"
aws --endpoint-url "$ENDPOINT" --region us-east-1 iam get-role --role-name kdiag-demo-nodegroup-role >/dev/null
aws --endpoint-url "$ENDPOINT" --region us-east-1 iam get-role --role-name kdiag-demo-good-role >/dev/null
echo "[gate] confirming kdiag-demo-missing-role is NOT present (deliberate fixture)"
if aws --endpoint-url "$ENDPOINT" --region us-east-1 iam get-role --role-name kdiag-demo-missing-role >/dev/null 2>&1; then
  echo "ERROR: kdiag-demo-missing-role should not exist" >&2
  exit 1
fi

echo "[gate] re-running vm-provision is idempotent"
ssh "$VM_HOST" 'bash ~/kdiag-deploy/vm_provision.sh' > /tmp/kdiag_reprovision.log 2>&1
echo "re-provision ok (log: /tmp/kdiag_reprovision.log)"

echo "[verify-phase-1] PASS"
