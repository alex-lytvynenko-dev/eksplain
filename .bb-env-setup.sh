#!/usr/bin/env bash
# bb runs this in every new worktree: install dependencies and enable the pre-push hook.
set -euo pipefail
export PATH="${PATH}:${HOME}/.local/bin:/opt/homebrew/bin:/usr/local/bin"
make setup
