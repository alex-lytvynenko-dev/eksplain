---
name: eks-research
description: Compare eksplain's built-in Kubernetes and EKS facts with the official documentation and report what is out of date. Use only when the prompt says to use the eks-research skill.
---

# EKS research

Report only. Do not edit files, commit, start threads or touch the live lab.

1. Collect the facts the code relies on: `EKS_STANDARD_SUPPORT_END` and `ADDON_MIN_COMPATIBLE_VERSION` in `checks/eks_version.py`, `KNOWN_DEPRECATED_BUILTIN_GVKS` in `checks/api_deprecated.py`, and thresholds, add-on names and remediation commands in the other checks.
2. Compare them with primary sources: the AWS EKS user guide, the AWS API reference, and kubernetes.io (deprecation guide, releases). Do not use blogs, and never fill a gap from memory.
3. Look for changes in EKS that make a check wrong or incomplete, for example a new authentication mode or a renamed add-on.

Report a table: fact, value in the code, official value, source link, and effect on users. Then list at most three suggested tasks, the most useful first, each worded so it can be given to `/lead`. List what you could not confirm separately. If nothing changed, one line is enough.
