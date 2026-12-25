# Working on eksplain

eksplain is a read-only diagnostic tool for Kubernetes and EKS. Start with README.md; docs/checks.md is the reference for every check.

## Rules
- Gate: `make check` must pass before a push. The pre-push hook runs it. Never use `--no-verify`.
- Work goes straight to `main`. Do not open pull requests. Never force-push.
- eksplain never writes to a cluster or to AWS. `backend/tests/unit/test_repo_guards.py` enforces this. A change to its allowlist or exemptions needs the owner's OK.
- Checks are pure functions over a snapshot. API calls belong in the collectors.
- Mark what is assumed. A check that works only because of the mock's data is a bug on real EKS.

## The live lab
The mock environment runs on the host `pi`, which also runs the owner's other services.
- Only the `env-keeper` thread runs anything there. Everyone else asks it for a scenario run.
- Make targets that change the lab require `LIVE=1`. Set it only after the owner has approved that specific run, and never work around the guard with direct `ssh`, `kubectl` or `helm`.
- Nobody reboots the host or touches services on it other than eksplain, its k3s cluster and moto.

## Roles
Role instructions are skills: `lead`, `check-builder`, `check-review`, `eks-research`, `env-keeper`. Follow one only when your prompt names it. Otherwise work normally and do not start other threads.
