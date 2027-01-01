<p align="center">
  <img src="docs/images/hero.svg" alt="eksplain: a lighthouse beam picks out one faulty container on a cargo ship. Slogan: Sheds light on every fault, for Kubernetes and Amazon EKS." width="100%">
</p>

# eksplain

**Why is it broken, and what do I type to fix it? eksplain answers both for Kubernetes and Amazon EKS, in your browser, without changing anything in your cluster.**

[![Release](https://img.shields.io/github/v/release/alex-lytvynenko-dev/eksplain?color=D9A441)](https://github.com/alex-lytvynenko-dev/eksplain/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-1D5560)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-1D5560)
![Cluster access: read-only](https://img.shields.io/badge/cluster_access-read--only-1D5560)

<p align="center">
  <img src="docs/images/demo.gif" alt="A short tour: the overview lights up a crashing pod, one click opens its problem with the cause and the commands to fix it, then the list of checks and the health score over time." width="100%">
</p>

<sub>Sample data. Try it on your own cluster with the one command below.</sub>

[Quick start](#quick-start) · [What you get](#what-you-get) · [What it checks](#what-it-checks) · [Install in EKS](#install-in-an-eks-cluster) · [Docs](#documentation)

## Quick start

Run eksplain on your computer against the cluster your `kubectl` points at. It needs only Docker:

```bash
docker run --rm -p 127.0.0.1:8000:8000 \
  -v ~/.kube:/root/.kube:ro -v ~/.aws:/root/.aws:ro -v eksplain-data:/data \
  ghcr.io/alex-lytvynenko-dev/eksplain
```

Then open <http://localhost:8000>. eksplain only reads from the cluster and from AWS.

- **EKS:** if your kubeconfig came from `aws eks update-kubeconfig`, eksplain takes the cluster name, region and profile from it and runs the EKS checks too. The AWS CLI is in the image. With SSO, run `aws sso login` first.
- **Credentials in environment variables:** leave out the `~/.aws` line and add `-e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN`.

### Local clusters

For a cluster on your own computer (kind, k3s, minikube) whose kubeconfig says `127.0.0.1`, on Linux replace `-p 127.0.0.1:8000:8000` with `--network host` and append `uvicorn eksplain.main:app --host 127.0.0.1` after the image name.

### Inside a cluster

```bash
helm install eksplain oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain -n eksplain --create-namespace
kubectl -n eksplain port-forward svc/eksplain 8000:8000
```

eksplain has no login, so do not expose it to a network you do not trust.

## What you get

- **The worst problem first.** Findings with one cause are one entry, named after the thing that is broken: "checkout-api keeps crashing", not "CrashLoopBackOff × 3".
- **The cause and the fix.** Each problem has steps in order, with commands that already hold your names and namespaces, and the log lines or events that prove it.
- **EKS causes.** IAM roles that do not exist, subnets running out of addresses, versions leaving support, missing drivers and broken node groups.
- **What changed.** When each problem first appeared, what is new or fixed since the last scan, and the health score over time.
- **Alerts.** New problems go to Slack or any webhook, once each, if you [turn that on](docs/api.md#alerts).
- **Less noise.** Mute what you know about, for a while or for good, with a reason.
- **Honest results.** The Checks page says what ran, what passed, and what was skipped and why.

It is free and open source. It needs no account, has no telemetry, and can only read your cluster.

| The problem and its fix | The checks that ran | On a phone |
|---|---|---|
| <img src="docs/images/problem.png" alt="A problem page with its cause, numbered steps with commands to copy, and the last log lines"> | <img src="docs/images/checks.png" alt="The Checks page, with the result of each check"> | <img src="docs/images/phone.png" alt="The Overview page on a phone, with the health score and the first problems"> |

## What it checks

Generic Kubernetes checks include crash loops, OOMKilled, image pull failures, pending pods, unbound PVCs, failing probes, NotReady nodes, services with no endpoints, CoreDNS, missing resource requests, and deprecated APIs.

EKS checks include cluster and add-on version, CNI IP exhaustion, aws-auth, IRSA, managed node groups, the EBS CSI driver, and load balancer provisioning.

Detection notes for each check are in [docs/checks.md](docs/checks.md).

## Install in an EKS cluster

The Kubernetes checks work with a plain `helm install`. The EKS checks also need a cluster name, a region and permission to read AWS.

1. Create an IAM role with the [permissions below](#iam-permissions).
2. Install with IRSA:

   ```bash
   helm upgrade --install eksplain oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain -n eksplain --create-namespace \
     --set aws.clusterName=<cluster-name> \
     --set aws.region=<region> \
     --set serviceAccount.annotations."eks\.amazonaws\.com/role-arn"=<role-arn>
   ```

   To use static keys instead of IRSA, set `aws.useStaticCredentials=true` and set `aws.existingSecret` to a
   Secret with keys `access-key-id` and `secret-access-key`. Leave it `false` with IRSA: boto3 prefers
   key variables over a web identity token.

   To keep findings history across pod restarts, add `--set persistence.enabled=true`. On EKS this
   needs the EBS CSI driver and a default StorageClass.

For Kubernetes checks only, leave `aws.clusterName` empty. In the cluster, the chart's role can only read.

### IAM permissions

The role needs **read-only** permissions for `eks:DescribeCluster`, `eks:ListNodegroups`,
`eks:DescribeNodegroup`, `eks:DescribeClusterVersions`, `eks:ListAddons`, `eks:DescribeAddon`,
`eks:DescribeAddonVersions`, `ec2:DescribeSubnets` and `iam:GetRole`, the exact calls
`aws_collector.py` makes. Nothing in this project calls a write or mutating AWS API.

`eks:DescribeClusterVersions` and `eks:DescribeAddonVersions` have
[no resource type](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonelastickubernetesservice.html),
so they need `"Resource": "*"`. `eks:DescribeAddon` is authorized against the add-on, not the cluster,
so a policy scoped to the cluster ARN denies it; allow
`arn:<partition>:eks:<region>:<account>:addon/<cluster-name>/*/*` (add-on name, then UUID).
`eks:DescribeClusterVersions`, `eks:DescribeAddonVersions`, `eks:ListAddons` and
`eks:DescribeAddon` are used only by `eks.version`. Without them every other check still works: `eks.version` takes support dates from a
built-in table and does not report on add-ons.

## Documentation

- [How it works](docs/how-it-works.md): a short guide for newcomers
- [Checks](docs/checks.md): what each check looks for and how
- [Dashboard](docs/dashboard.md): the pages, the health score, muting and history
- [REST API](docs/api.md)
- [Development](docs/development.md): architecture, tests, new checks and the mock lab
- [Changelog](CHANGELOG.md)

## License

Copyright 2026 Oleksiy Lytvynenko.

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE).
