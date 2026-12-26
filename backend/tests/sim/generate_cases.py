"""Ask a local model for more evidence for the situations in situations.py.

Needs an OpenAI-compatible server such as llama.cpp. Nothing leaves this machine. Run from
backend/:  .venv/bin/python -m tests.sim.generate_cases --per-situation 3
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from tests.sim.situations import SITUATIONS, Case

CASES_DIR = Path(__file__).parent / "cases"
_S = {"type": "string"}
_I = {"type": "integer"}


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_CONTAINER = _object(
    name=_S,
    image=_S,
    ready={"type": "boolean"},
    restart_count=_I,
    state={"enum": ["running", "waiting", "terminated"]},
    reason=_S,
    message=_S,
    exit_code=_I,
    last_reason=_S,
    last_exit_code=_I,
    log=_S,
)
_EVENT = _object(
    type={"enum": ["Normal", "Warning"]},
    reason=_S,
    message=_S,
    count=_I,
    minutes_ago=_I,
)


def schema(situation: str) -> dict[str, Any]:
    # A pod without a node has no container statuses. The model forgets this if it may.
    limit = 0 if "containers and init_containers are empty" in SITUATIONS[situation].story else 3
    containers = {"type": "array", "items": _CONTAINER, "maxItems": limit}
    return _object(
        pod=_object(
            name=_S,
            namespace=_S,
            node_name=_S,
            phase={"enum": ["Pending", "Running", "Succeeded", "Failed"]},
            owner_kind={"enum": ["ReplicaSet", "StatefulSet", "DaemonSet", "Job"]},
            owner_name=_S,
            init_containers=containers,
            containers=containers,
        ),
        events={"type": "array", "items": _EVENT, "maxItems": 5},
    )


PROMPT = """\
You write test data for a Kubernetes diagnostic tool: the state of one pod and its events.
Write exactly what a real kubelet, scheduler and container runtime would write, with their real
wording. Follow the situation exactly and add no other problem.
Use an empty string or 0 for a field that does not apply. `reason`, `message` and `exit_code`
describe the current state; `last_reason` and `last_exit_code` describe how the previous run of the
container ended. Use init_containers only if the situation mentions one. Logs have at most 5 short
lines. Use realistic names from the field of {theme}.

Situation: {story}"""
THEMES = ["online payments", "video streaming", "hospital records", "weather data", "logistics",
          "online games", "banking reports", "machine learning", "a news site"]  # fmt: skip
_NAME = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?")


def problem(situation: str, case: Case) -> str | None:
    """Why this case cannot be used, or None."""
    pod = case["pod"]
    if not _NAME.fullmatch(pod["name"]) or not _NAME.fullmatch(pod["namespace"]):
        return "invalid name"
    containers = pod["containers"] + pod["init_containers"]
    if any((c["state"] == "running") == bool(c["reason"]) for c in containers):
        return "reason does not fit the container state"
    if len({c["name"] for c in containers}) != len(containers):
        return "duplicate container name"
    if not SITUATIONS[situation].facts(case):
        return "does not show the situation"
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-situation", type=int, default=3)
    parser.add_argument("--only", nargs="*", default=list(SITUATIONS))
    parser.add_argument("--url", default="http://127.0.0.1:9931/v1/chat/completions")
    parser.add_argument("--model", default="unsloth/Qwen4-35B-A3B-GGUF:IQ3_XXS")
    args = parser.parse_args()
    accepted = rejected = 0
    with httpx.Client(timeout=600) as http:
        for number, situation in enumerate(args.only):
            path = CASES_DIR / f"{situation}.json"
            cases: list[Case] = json.loads(path.read_text()) if path.exists() else []
            for attempt in range(args.per_situation * 2):
                if len(cases) >= args.per_situation:
                    break
                theme = THEMES[(number + attempt) % len(THEMES)]
                text = PROMPT.format(theme=theme, story=SITUATIONS[situation].story)
                started = time.monotonic()
                response = http.post(
                    args.url,
                    json={
                        "model": args.model,
                        "messages": [{"role": "user", "content": text}],
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": "case",
                                "strict": True,
                                "schema": schema(situation),
                            },
                        },
                        "max_tokens": 2000,
                    },
                )
                response.raise_for_status()
                try:
                    case = json.loads(response.json()["choices"][0]["message"]["content"])
                    reason = problem(situation, case)
                except (ValueError, KeyError) as exc:
                    reason = f"unusable answer: {exc}"
                seconds = time.monotonic() - started
                print(f"{situation}: {reason or 'ok'} ({seconds:.0f}s)", flush=True)
                if reason:
                    rejected += 1
                    continue
                accepted += 1
                cases.append(case)
                path.write_text(json.dumps(cases, indent=1, ensure_ascii=False) + "\n")
    print(f"accepted {accepted}, rejected {rejected}")


if __name__ == "__main__":
    main()
