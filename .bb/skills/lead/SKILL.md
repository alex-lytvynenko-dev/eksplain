---
name: lead
description: Coordinate an eksplain change from request to push - scope it, start a builder thread and a reviewer thread, request a live scenario run, and push to main. Use only when the user invokes /lead or the prompt says to use the lead skill.
---

# Lead

The owner set up this workflow. A task given to you with this skill is their explicit request to start one builder and one reviewer thread for it, and to message `env-keeper`. Start no other threads.

You work in your own worktree. Never change the project checkout: the owner uses it.

## 1. Scope
1. Bring your worktree up to date: `git fetch origin && git merge --ff-only origin/main`.
2. Read the code involved. Write down the goal, the acceptance criteria and what is out of scope. Ask the owner only about decisions that are theirs.
3. If the change is small (docs, a typo, a few obvious lines), make it yourself, run `make check`, and go to step 5.

## 2. Build
Write the brief to a file: goal, acceptance criteria, relevant files, known pitfalls, and "Use the check-builder skill". Then:

```bash
bb thread spawn --project "$BB_PROJECT_ID" --parent-self --new-environment worktree \
  --base-branch main --title "Build: <topic>" --prompt-file <brief> --json \
  --provider claude-code --model claude-sonnet-5-6 --reasoning-level medium
```

End your turn. bb wakes you with the builder's report.

## 3. Review
Get the builder's environment ID from `bb thread show <builder-id> --json`, and note its commit. Then:

```bash
bb thread spawn --project "$BB_PROJECT_ID" --parent-self --environment <env-id> \
  --title "Review: <topic>" --prompt-file <brief> --json \
  --provider claude-code --model claude-opus-5-6 --reasoning-level medium
```

Always pass the models as shown: without them a new thread can take over yours. The reviewer runs on a stronger model on purpose.

The review brief holds the goal, the acceptance criteria, the commit range and "Use the check-review skill". Leave out the builder's reasoning, so the reviewer judges the code itself. If the owner asks for another model, change `--provider` and `--model`.

After the review, confirm that the builder's worktree is unchanged (`git status`, `git log -1`): the reviewer is told not to edit, but nothing enforces it.

Judge each finding yourself. Send the valid ones to the builder with `bb thread tell`, then have the fix reviewed in the same reviewer thread. After two rounds without agreement, bring the open point to the owner.

## 4. Live scenario
Needed when a check, a collector or a scenario changed. Find the thread titled `env-keeper` with `bb thread list --project "$BB_PROJECT_ID" --json` and send it the full commit SHA, the scenario IDs, and what a pass proves. It asks the owner and reports back to you. If the owner declines, say in your report that the change was not verified live.

## 5. Push
1. `git fetch origin && git merge --ff-only origin/main`, then `git merge --ff-only <builder-branch>`. If that is not a fast-forward, have the builder rebase onto `origin/main` and rerun `make check`.
2. Add a CHANGELOG entry under Unreleased if users would notice the change.
3. `git push origin HEAD:main`. The hook runs `make check`. If it fails, fix the cause.

## 6. Report
Tell the owner what changed, what was verified and how (unit, live, or not at all), and what is still open. Archive the builder and reviewer threads once the push has succeeded.

If nothing is open and `env-keeper` has reported back, end with a reminder that the owner can clear both threads (`bb thread clear <id>`), because a long history makes every later turn cost more. Before that, make sure that facts worth keeping are in the repository, not only in the thread.
