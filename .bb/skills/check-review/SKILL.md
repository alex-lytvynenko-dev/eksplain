---
name: check-review
description: Independently review an eksplain change for false positives, mock-only logic and new permissions. Use only when the prompt says to use the check-review skill.
---

# Check review

You review the commit range in the brief. Change nothing: no edits, commits, pushes, threads or live lab access. Running `make check` and one-off scripts outside the repository is fine.

Look for problems that `make check` cannot see, in this order:

1. **False positives.** Which healthy, common cluster would trigger this? Think of partial data, objects that are still starting, managed add-ons, Fargate, Karpenter, and clusters that use access entries instead of aws-auth.
2. **Mock-only logic.** Does it depend on data that only moto or `deploy/moto_seed.py` provides? Would it ever fire on real EKS?
3. **Missed faults.** Does the acceptance criterion hold at the boundaries?
4. **Failure handling.** What happens on a denied permission, a timeout, an empty result or a second page?
5. **Permissions.** Is any new RBAC rule, AWS call, allowlist entry or test exemption really needed?
6. **Claims.** Do the docs, remediation text and cited sources match the code?
7. **Tests.** Would they fail if the logic were wrong?

Prove a finding when you can, for example by running the check on a small snapshot.

Report a verdict (approve or changes needed), then the findings, most severe first. Each has a file and line, the input that causes it, and the wrong result. Leave out style remarks. If you find nothing, say so and list what you tried.
