# Simulator

Runs eksplain on many made-up clusters and compares its findings with the right answer. It needs no cluster, no AWS and no model.

```bash
cd backend
.venv/bin/python -m tests.sim.simulate --clusters 5000                       # only what should work
.venv/bin/python -m tests.sim.simulate --clusters 5000 --include-known-gaps  # what does not work yet
```

`make check` runs every situation alone and 40 random clusters (`test_sim.py`).

- `fake_api.py` serves raw Kubernetes API JSON to the real collector, so the collector is tested too.
- `simulate.py` builds a healthy cluster, adds random *situations* and knows which findings must follow. Names that start with `ok_` are healthy but look suspicious: nothing may be reported.
- `KNOWN_GAPS` in `simulate.py` lists the situations that eksplain gets wrong today. When you fix one, a test fails until you remove its line.

## See the dashboard with a made-up cluster

```bash
(cd ../frontend && npm run build)
.venv/bin/python -m tests.sim.serve            # http://localhost:8000
curl -X POST http://localhost:8000/sim/large   # faulty, large, healthy, no-aws, unreadable or slow
```

`make test-ui` runs the browser tests in `frontend/e2e/` against it.

## Pod situations written by a local model

`situations.py` describes what happened to a pod and which check must report it. A person decides that. A local model (Qwen4) only writes the evidence: names, images, event messages and logs. The results are in `cases/`, so tests never call the model.

`problem()` in `generate_cases.py` rejects a case that does not show its situation. Read new cases before you commit them: the model can still write something that a real cluster would not.

```bash
.venv/bin/python -m tests.sim.generate_cases --per-situation 5   # adds what is missing
```
