# The options are part of SHELL because macOS ships GNU Make 3.81, which ignores .SHELLFLAGS.
# Without pipefail, `tool | tee log` succeeds even when the tool fails.
SHELL := /bin/bash -eu -o pipefail
.ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
VM_HOST ?= pi
LOGDIR := $(.ROOT)/logs
TS := $(shell date +%Y%m%dT%H%M%S)

$(LOGDIR):
	mkdir -p $(LOGDIR)

.PHONY: vm-ip
vm-ip:
	@ssh -G $(VM_HOST) | awk '/^hostname /{print $$2}'

.PHONY: check-vm
check-vm: | $(LOGDIR)
	@ssh -o BatchMode=yes -o ConnectTimeout=5 $(VM_HOST) true
	@ssh -o BatchMode=yes -o ConnectTimeout=5 $(VM_HOST) 'sudo -n true'
	@echo "[check-vm] VM reachable, passwordless sudo OK"

.PHONY: bootstrap-mac
bootstrap-mac: | $(LOGDIR)
	@echo "[bootstrap-mac] installing/checking Mac-side tools" | tee $(LOGDIR)/bootstrap-mac.$(TS).log
	@command -v brew >/dev/null || (echo "Homebrew missing, install manually" && exit 1)
	@command -v uv >/dev/null || brew install uv
	@command -v helm >/dev/null || brew install helm
	@command -v kubectl >/dev/null || brew install kubectl
	@command -v node >/dev/null || brew install node
	@if [ -d backend ]; then cd backend && uv sync --all-extras 2>&1 | tee -a $(LOGDIR)/bootstrap-mac.$(TS).log; else echo "backend/ not scaffolded yet, skipping uv sync"; fi
	@if [ -d frontend ]; then cd frontend && npm install 2>&1 | tee -a $(LOGDIR)/bootstrap-mac.$(TS).log; else echo "frontend/ not scaffolded yet, skipping npm install"; fi
	@echo "[bootstrap-mac] done"

.PHONY: _vm-provision
_vm-provision: | $(LOGDIR)
	@echo "[vm-provision] provisioning VM (idempotent)" | tee $(LOGDIR)/vm-provision.$(TS).log
	@rsync -az --delete deploy/ $(VM_HOST):~/eksplain-deploy/ 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@ssh $(VM_HOST) 'bash ~/eksplain-deploy/vm_provision.sh' 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@ssh $(VM_HOST) 'bash ~/eksplain-deploy/k3s_labels.sh' 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@$(MAKE) kubeconfig
	@ssh $(VM_HOST) 'EKSPLAIN_UV=$$HOME/.local/bin/uv; cd ~/eksplain-deploy && $$EKSPLAIN_UV run --python 3.12 --with boto3 python3 moto_seed.py' 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@echo "[vm-provision] done"

.PHONY: _kubeconfig
_kubeconfig: | $(LOGDIR)
	@bash deploy/kubeconfig_fetch.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/kubeconfig.$(TS).log

.PHONY: _verify-env
_verify-env: | $(LOGDIR)
	@bash deploy/verify_env.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/verify-env.$(TS).log

.PHONY: _scenarios
_scenarios: | $(LOGDIR)
	@KUBECONFIG=$$HOME/.kube/eksplain-config bash deploy/scenarios_apply.sh apply 2>&1 | tee $(LOGDIR)/scenarios.$(TS).log

.PHONY: _scenarios-clean
_scenarios-clean: | $(LOGDIR)
	@KUBECONFIG=$$HOME/.kube/eksplain-config bash deploy/scenarios_apply.sh clean 2>&1 | tee $(LOGDIR)/scenarios-clean.$(TS).log

# Dependencies are reinstalled only when a lockfile changes, so the checks below also
# work in a sandbox without network access or a writable uv cache.
backend/.venv/.synced: backend/uv.lock backend/pyproject.toml
	cd backend && uv sync --all-extras
	@touch $@

frontend/node_modules/.synced: frontend/package-lock.json
	cd frontend && npm ci
	@touch $@

.PHONY: setup
setup: backend/.venv/.synced frontend/node_modules/.synced
	@# All worktrees share this setting. Writing it only when it is missing keeps worktrees
	@# that are set up at the same time from colliding on git's config lock.
	@[[ "$$(git config --get core.hooksPath)" == .githooks ]] || git config core.hooksPath .githooks

# The gate: everything that can be checked without the lab. Run by .githooks/pre-push and CI.
.PHONY: check
check: lint typecheck test ui-check
	@echo "[check] PASS"

.PHONY: lint
lint: backend/.venv/.synced | $(LOGDIR)
	cd backend && .venv/bin/ruff check . 2>&1 | tee $(LOGDIR)/lint.$(TS).log

.PHONY: fmt
fmt: backend/.venv/.synced
	cd backend && .venv/bin/ruff format .

.PHONY: typecheck
typecheck: backend/.venv/.synced | $(LOGDIR)
	cd backend && .venv/bin/mypy src 2>&1 | tee $(LOGDIR)/typecheck.$(TS).log

.PHONY: test
test: backend/.venv/.synced | $(LOGDIR)
	cd backend && .venv/bin/python -m pytest -q 2>&1 | tee $(LOGDIR)/test.$(TS).log

.PHONY: ui-check
ui-check: frontend/node_modules/.synced | $(LOGDIR)
	cd frontend && (npm run lint && npm run build) 2>&1 | tee $(LOGDIR)/ui-check.$(TS).log

# Browser tests with a made-up cluster. Once per machine: cd frontend && npx playwright install chromium
.PHONY: test-ui
test-ui: backend/.venv/.synced ui-check | $(LOGDIR)
	cd frontend && npx playwright test 2>&1 | tee $(LOGDIR)/test-ui.$(TS).log

.PHONY: _verify-backend
_verify-backend: lint typecheck test | $(LOGDIR)
	@bash deploy/verify_backend.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/verify-backend.$(TS).log

.PHONY: _verify-checks
_verify-checks: lint typecheck test | $(LOGDIR)
	@bash deploy/verify_checks.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/verify-checks.$(TS).log

.PHONY: e2e
e2e: | $(LOGDIR)
	KUBECONFIG=$$HOME/.kube/eksplain-config cd backend && uv run python ../tests/e2e/check_scenarios.py 2>&1 | tee $(LOGDIR)/e2e.$(TS).log

.PHONY: _verify-ui
_verify-ui: | $(LOGDIR)
	cd frontend && npm install && npm run build 2>&1 | tee $(LOGDIR)/verify-ui.$(TS).log
	@bash deploy/verify_ui.sh $(VM_HOST) 2>&1 | tee -a $(LOGDIR)/verify-ui.$(TS).log

.PHONY: _deploy
_deploy: | $(LOGDIR)
	@bash deploy/build_and_import.sh $(VM_HOST) $(LOGDIR)/image-tag.$(TS) 2>&1 | tee $(LOGDIR)/deploy.$(TS).log
	@VM_IP=$$(ssh -G $(VM_HOST) | awk '/^hostname /{print $$2}'); \
	TAG=$$(cat $(LOGDIR)/image-tag.$(TS)); \
	echo "[deploy] image tag $$TAG, moto endpoint via VM_IP=$$VM_IP"; \
	KUBECONFIG=$$HOME/.kube/eksplain-config helm upgrade --install eksplain deploy/helm/eksplain -n eksplain --create-namespace \
	  --set image.repository=eksplain --set-string image.tag="$$TAG" \
	  --set service.type=NodePort --set persistence.enabled=true \
	  --set aws.endpointUrl="http://$$VM_IP:5005" --set aws.clusterName=demo \
	  --set aws.useStaticCredentials=true \
	  --wait --timeout 3m 2>&1 | tee -a $(LOGDIR)/deploy.$(TS).log; \
	bash deploy/remove_old_images.sh $(VM_HOST) "$$TAG" 2>&1 | tee -a $(LOGDIR)/deploy.$(TS).log

.PHONY: _verify-deploy
_verify-deploy: | $(LOGDIR)
	@bash deploy/verify_deploy.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/verify-deploy.$(TS).log

.PHONY: _verify-clean
_verify-clean: | $(LOGDIR)
	@$(MAKE) scenarios-clean
	@$(MAKE) verify-all 2>&1 | tee $(LOGDIR)/verify-clean.$(TS).log

# NOTE: deliberately runs the self-contained verify-* targets,
# not the raw `scenarios`/`e2e` targets directly. Those two don't start a backend
# or clean up after themselves; chaining them bare left scenario mutations
# (eks.nodegroup's node relabel, eks.auth's aws-auth patch) applied-but-uncleaned
# when the next apply cycle ran on top, so a later cleanup.sh would
# capture-and-"restore" the already-broken state as if it were correct,
# permanently corrupting the mock environment's baseline.
.PHONY: _verify-all
_verify-all:
	@$(MAKE) lint
	@$(MAKE) typecheck
	@$(MAKE) test
	@$(MAKE) verify-checks
	@$(MAKE) verify-ui
	@$(MAKE) verify-deploy

.PHONY: _scenario
_scenario: backend/.venv/.synced | $(LOGDIR)
	@bash deploy/verify_scenario.sh $(VM_HOST) "$(ID)" 2>&1 | tee $(LOGDIR)/scenario.$(TS).log

# Read-only, so it needs neither LIVE=1 nor the lock.
.PHONY: env-status
env-status:
	@bash deploy/env_status.sh $(VM_HOST)

# Targets that can change the lab. Each one runs its `_<name>` recipe through
# deploy/with_lab.sh, which requires LIVE=1 and allows one run at a time.
LIVE_TARGETS := vm-provision kubeconfig verify-env scenarios scenarios-clean scenario \
	verify-backend verify-checks verify-ui deploy verify-deploy verify-clean verify-all

.PHONY: $(LIVE_TARGETS)
$(LIVE_TARGETS):
	@LIVE="$(LIVE)" bash deploy/with_lab.sh "$(VM_HOST)" $@ $(MAKE) --no-print-directory _$@
