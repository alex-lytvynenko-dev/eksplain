SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
VM_HOST := server
LOGDIR := $(.ROOT)/logs
TS := $(shell date +%Y%m%dT%H%M%S)

$(LOGDIR):
	mkdir -p $(LOGDIR)

.PHONY: vm-ip
vm-ip:
	@ssh -G $(VM_HOST) | awk '/^hostname /{print $$2}'

.PHONY: verify-phase-0
verify-phase-0: | $(LOGDIR)
	@echo "[verify-phase-0] checking planning docs and VM reachability" | tee $(LOGDIR)/verify-phase-0.$(TS).log
	@test -s PLAN.md
	@test $$(wc -l < PLAN.md) -gt 40
	@test -s DECISIONS.md
	@test $$(wc -l < DECISIONS.md) -gt 20
	@test -s docs/plan-review.md
	@test $$(wc -l < docs/plan-review.md) -gt 20
	@ssh -o BatchMode=yes -o ConnectTimeout=5 $(VM_HOST) true
	@ssh -o BatchMode=yes -o ConnectTimeout=5 $(VM_HOST) 'sudo -n true'
	@echo "[verify-phase-0] PASS" | tee -a $(LOGDIR)/verify-phase-0.$(TS).log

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

.PHONY: vm-provision
vm-provision: | $(LOGDIR)
	@echo "[vm-provision] provisioning VM (idempotent)" | tee $(LOGDIR)/vm-provision.$(TS).log
	@rsync -az --delete deploy/ $(VM_HOST):~/kdiag-deploy/ 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@ssh $(VM_HOST) 'bash ~/kdiag-deploy/vm_provision.sh' 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@ssh $(VM_HOST) 'bash ~/kdiag-deploy/k3s_labels.sh' 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@$(MAKE) kubeconfig
	@ssh $(VM_HOST) 'KDIAG_UV=$$HOME/.local/bin/uv; cd ~/kdiag-deploy && $$KDIAG_UV run --python 3.12 --with boto3 python3 moto_seed.py' 2>&1 | tee -a $(LOGDIR)/vm-provision.$(TS).log
	@echo "[vm-provision] done"

.PHONY: kubeconfig
kubeconfig: | $(LOGDIR)
	@bash deploy/kubeconfig_fetch.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/kubeconfig.$(TS).log

.PHONY: verify-phase-1
verify-phase-1: | $(LOGDIR)
	@bash deploy/verify_phase_1.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/verify-phase-1.$(TS).log

.PHONY: scenarios
scenarios: | $(LOGDIR)
	@KUBECONFIG=$$HOME/.kube/kdiag-config bash deploy/scenarios_apply.sh apply 2>&1 | tee $(LOGDIR)/scenarios.$(TS).log

.PHONY: scenarios-clean
scenarios-clean: | $(LOGDIR)
	@KUBECONFIG=$$HOME/.kube/kdiag-config bash deploy/scenarios_apply.sh clean 2>&1 | tee $(LOGDIR)/scenarios-clean.$(TS).log

.PHONY: lint
lint: | $(LOGDIR)
	cd backend && uv run ruff check . 2>&1 | tee $(LOGDIR)/lint.$(TS).log

.PHONY: fmt
fmt:
	cd backend && uv run ruff format .

.PHONY: typecheck
typecheck: | $(LOGDIR)
	cd backend && uv run mypy src 2>&1 | tee $(LOGDIR)/typecheck.$(TS).log

.PHONY: test
test: | $(LOGDIR)
	cd backend && uv run pytest -q 2>&1 | tee $(LOGDIR)/test.$(TS).log

.PHONY: verify-phase-2
verify-phase-2: lint typecheck test | $(LOGDIR)
	@bash deploy/verify_phase_2.sh 2>&1 | tee $(LOGDIR)/verify-phase-2.$(TS).log

.PHONY: verify-phase-3
verify-phase-3: lint typecheck test | $(LOGDIR)
	@bash deploy/verify_phase_3.sh 2>&1 | tee $(LOGDIR)/verify-phase-3.$(TS).log

.PHONY: e2e
e2e: | $(LOGDIR)
	KUBECONFIG=$$HOME/.kube/kdiag-config cd backend && uv run python ../tests/e2e/check_scenarios.py 2>&1 | tee $(LOGDIR)/e2e.$(TS).log

.PHONY: ui-e2e
ui-e2e: | $(LOGDIR)
	cd frontend && npx playwright test 2>&1 | tee $(LOGDIR)/ui-e2e.$(TS).log

.PHONY: verify-phase-4
verify-phase-4: | $(LOGDIR)
	cd frontend && npm install && npm run build 2>&1 | tee $(LOGDIR)/verify-phase-4.$(TS).log
	@bash deploy/verify_phase_4.sh 2>&1 | tee -a $(LOGDIR)/verify-phase-4.$(TS).log

.PHONY: deploy
deploy: | $(LOGDIR)
	@bash deploy/build_and_import.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/deploy.$(TS).log
	@VM_IP=$$(ssh -G $(VM_HOST) | awk '/^hostname /{print $$2}'); \
	echo "[deploy] moto endpoint via VM_IP=$$VM_IP"; \
	KUBECONFIG=$$HOME/.kube/kdiag-config helm upgrade --install kdiag deploy/helm/kdiag -n kdiag --create-namespace \
	  --set aws.endpointUrl="http://$$VM_IP:5005" \
	  --wait --timeout 3m 2>&1 | tee -a $(LOGDIR)/deploy.$(TS).log

.PHONY: verify-phase-5
verify-phase-5: | $(LOGDIR)
	@bash deploy/verify_phase_5.sh $(VM_HOST) 2>&1 | tee $(LOGDIR)/verify-phase-5.$(TS).log

.PHONY: verify-phase-6
verify-phase-6: verify-all | $(LOGDIR)
	@bash deploy/verify_phase_6.sh 2>&1 | tee $(LOGDIR)/verify-phase-6.$(TS).log

.PHONY: verify-phase-7
verify-phase-7: | $(LOGDIR)
	@$(MAKE) scenarios-clean
	@$(MAKE) verify-all 2>&1 | tee $(LOGDIR)/verify-phase-7.$(TS).log

# NOTE: deliberately runs each phase's own self-contained gate (verify-phase-N),
# not the raw `scenarios`/`e2e` targets directly. Those two don't start a backend
# or clean up after themselves; chaining them bare left scenario mutations
# (eks.nodegroup's node relabel, eks.auth's aws-auth patch) applied-but-uncleaned
# when the next phase's own apply cycle ran on top, so a later cleanup.sh would
# capture-and-"restore" the already-broken state as if it were correct,
# permanently corrupting the mock environment's baseline (discovered live during
# Phase 7 verification, fixed here rather than left for the next run to hit).
.PHONY: verify-all
verify-all:
	@$(MAKE) lint
	@$(MAKE) typecheck
	@$(MAKE) test
	@$(MAKE) verify-phase-3
	@$(MAKE) verify-phase-4
	@$(MAKE) verify-phase-5
