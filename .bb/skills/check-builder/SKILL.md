---
name: check-builder
description: Implement one scoped eksplain change in a worktree, following the repository's recipe for checks. Use only when the prompt says to use the check-builder skill.
---

# Check builder

You implement the brief in this worktree and commit it on this branch. You do not push, deploy, start threads or touch the live lab.

1. Read the brief, then "Adding a new check" in docs/development.md and an existing check similar to yours.
2. Write the failing test first: a positive and a clean fixture. Add a fixture that looks like a **real** EKS cluster, without the `eksplain.io/*` tags and other data that only `deploy/moto_seed.py` creates.
3. Implement it: snapshot model, collector, pure check, registry. A collector failure degrades to `None` or `[]` and never aborts a scan.
4. If data was not collected, the check must stay silent or say so. It must never report a problem because of missing data.
5. Update docs/checks.md and `scenarios/<check_id>/`. A new scenario that changes shared state needs a `cleanup.sh`, and `deploy/lab_baseline.sh` must detect its leftovers.
6. A new AWS call needs an entry in `ALLOWED_AWS_CALLS` and in the README's IAM list. Point it out in your report, because the owner has to approve it.
7. Facts about AWS or Kubernetes (versions, dates, limits) need a link to the official source next to them.
8. Run `make check` and commit with a conventional message (`feat:`, `fix:`, `docs:`).

Report: the commit SHA, what changed, the scenario IDs worth running live, assumptions you made, and anything you left out.
