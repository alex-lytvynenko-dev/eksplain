# How eksplain works

A short guide for people who are new to the project. The details are in the files named at the end.

## In plain words

A Kubernetes cluster is like a port that runs many containers. When something breaks, the reason is spread over many places. eksplain is an inspector: it walks through the port, writes down what it sees, compares that with a list of known problems, and shows each problem with the evidence and a way to fix it. It only looks. It cannot change anything in the cluster or in AWS.

To test the inspector safely, there is a small practice port: the **lab**. It runs on a Raspberry Pi. We break something in it on purpose, check that eksplain finds it, and repair it again.

## One scan, step by step

1. **Collect.** The collectors read the cluster through the Kubernetes API, and AWS through boto3. The result is a *snapshot*: plain data about one moment.
2. **Check.** 24 checks look at the snapshot. Each one knows one kind of problem, for example `pod.crashloop`. Checks never call an API, so they can be tested without a cluster.
3. **Report.** Each problem becomes a *finding*: severity, resource, evidence, probable cause, and how to fix it.
4. **Show.** The latest findings are served by a REST API, and their history and mutes are kept in a small SQLite database. The dashboard updates live. A new scan starts every 60 seconds, or when you press "Scan now".

## The lab on the Raspberry Pi

A real EKS cluster costs money, and breaking one on purpose is a bad idea. The lab imitates one on a single machine, the host with the ssh alias `pi`.

| Part | What it is | What it stands for on real EKS |
|---|---|---|
| k3s | A small but real Kubernetes, with one node. It runs as a system service | The EKS cluster |
| moto | A program that answers like AWS, from made-up data in memory. System service `eksplain-moto`, port 5005 | The AWS APIs: EKS, IAM, EC2 |
| `deploy/moto_seed.py` | Fills moto with a cluster named `demo`, node groups, subnets and IAM roles, each time moto starts | Your AWS account |
| `deploy/eks_mock_objects.yaml`, `deploy/k3s_labels.sh` | Add what an EKS cluster would have: the `aws-auth` ConfigMap, an `aws-node` stand-in, storage classes, node labels | What EKS and its add-ons install |
| eksplain | One pod in the namespace `eksplain`, installed with Helm. It serves both the API and the dashboard | The same |

What is real: Kubernetes, the pods and their failures. What is imitated: everything about AWS. A check that passes in the lab can still be wrong on real EKS, because moto does not support every AWS call.

A few findings are always there on purpose, such as an old EKS version and a ServiceAccount whose IAM role does not exist. The lab is "clean" when no scenario is applied, not when there are no findings.

How the parts talk to each other:

```
Mac: make, helm, kubectl
 |-- ssh ----------------> Pi: build the image, start services
 |-- Kubernetes API -----> k3s (port 6443): install eksplain, apply scenarios
 '-- browser ------------> dashboard (port 30080)

Pi: eksplain pod --reads--> k3s API          (nodes, pods, services, events, ...)
                 --reads--> moto, port 5005  (cluster "demo", node groups, subnets, IAM roles)
                 --serves-> /api and the dashboard on port 8000,
                            opened to the network as NodePort 30080
```

The image is built on the Pi and loaded straight into k3s, so there is no image registry. Every build gets its own tag, so Kubernetes always starts a new pod. The pod may only `get`, `list` and `watch`, so it cannot change the cluster. On real EKS the same code runs with other settings: no moto address, and real AWS credentials.

### Open the dashboard

The dashboard is on port **30080** of the Pi. On the same network no ssh tunnel is needed. This opens it on a Mac:

```bash
open "http://$(ssh -G pi | awk '/^hostname /{print $2}'):30080"
```

If you can reach the Pi only through ssh, forward port 30080. Keep this running and open <http://localhost:30080>:

```bash
ssh -N -L "30080:$(ssh -G pi | awk '/^hostname /{print $2}'):30080" pi
```

The dashboard shows what eksplain found in the lab cluster. For the health of the lab itself (node, clean state, dashboard, free memory), run `make env-status`. It only reads.

### Control the lab

Everything is started from the Mac with `make`. The commands reach the Pi over ssh and the cluster with the kubeconfig `~/.kube/eksplain-config`.

| Command | What it does |
|---|---|
| `make env-status` | Health report. Changes nothing |
| `make scenario ID=pod.crashloop LIVE=1` | Breaks one thing, waits for the finding, repairs it, and confirms that the lab is clean |
| `make deploy LIVE=1` | Builds eksplain from your checkout and installs it on the Pi |
| `make vm-provision LIVE=1` | Installs k3s and moto |

`LIVE=1` means "yes, change the lab". Without it these commands refuse to run. They also check that they talk to the right machine, and a lock lets only one run at a time. The Pi also runs other services of the owner, so agents need the owner's approval for each of these runs, and only the `env-keeper` agent does them.

A *scenario* is a folder in `scenarios/` with the same name as the check it tests. It holds what to break and the finding to expect (`expected.json`). Normally none is applied. Most scenarios create their own namespace. `dns.coredns`, `eks.auth` and `eks.nodegroup` change something that the whole cluster shares, so they save the original first and put it back.

## Three ways to test

| Where | What | When |
|---|---|---|
| Unit tests, `make check` | Checks against small saved snapshots. No cluster | Before every push |
| Simulator, `backend/tests/sim/` | Thousands of random clusters with known problems, in memory | Part of `make check`; longer runs by hand |
| Lab | One real problem in a real Kubernetes | After a check, a collector or a scenario changed |

## Agents that work on the project

They run in [bb](https://getbb.app). Their instructions are in `.bb/skills/`.

- **lead** plans a change, starts a *builder* and a *reviewer*, and pushes the result.
- **env-keeper** is the only one that touches the lab.
- **explain** answers questions about the project. It runs on a local model and can only read files (`.opencode/opencode.json`).

## Where to read more

| Question | File |
|---|---|
| What does a check look for? | `docs/checks.md` (long: search for the check's name) |
| Installation, real EKS | `README.md` |
| Architecture, tests, adding a check | `docs/development.md` |
| REST API | `docs/api.md` |
| Dashboard code | `docs/dashboard.md` |
| Lab scripts | `Makefile`, `deploy/` |
