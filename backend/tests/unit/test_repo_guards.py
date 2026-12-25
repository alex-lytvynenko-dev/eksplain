"""Repository rules that no single check's tests would notice being broken: every check
is complete, and eksplain stays read-only towards Kubernetes and AWS."""

from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import botocore.session
import pytest
import yaml
from botocore import xform_name

from eksplain.checks.registry import CHECKS

ROOT = Path(__file__).resolve().parents[3]
CHECK_IDS = [check.id for check in CHECKS]

# Checks that cannot have a live scenario, with the reason.
NO_LIVE_SCENARIO = {
    "node.notready": "the lab has one node, so breaking it would take the lab down",
}

READ_VERBS = {"get", "list", "watch"}

# Adding a call here also means adding its IAM permission to the README.
ALLOWED_AWS_CALLS = {
    "eks": {
        "describe_cluster",
        "list_nodegroups",
        "describe_nodegroup",
        "describe_cluster_versions",
        "list_addons",
        "describe_addon",
        "describe_addon_versions",
    },
    "ec2": {"describe_subnets"},
    "iam": {"get_role"},
}


@pytest.mark.parametrize("check_id", CHECK_IDS)
def test_check_is_complete(check_id: str) -> None:
    headings = re.findall(r"^## (\S+)$", (ROOT / "docs/checks.md").read_text(), re.MULTILINE)
    assert check_id in headings, f"add a '## {check_id}' section to docs/checks.md"

    test_file = ROOT / "backend/tests/unit" / f"test_{check_id.replace('.', '_')}.py"
    assert test_file.exists(), f"add {test_file.relative_to(ROOT)}"

    expected = ROOT / "scenarios" / check_id / "expected.json"
    if check_id in NO_LIVE_SCENARIO:
        assert not expected.exists(), f"{check_id} has a scenario; remove its exemption"
    else:
        assert expected.exists(), f"add {expected.relative_to(ROOT)} or an exemption"


def test_scenarios_match_registered_checks() -> None:
    for directory in (ROOT / "scenarios").iterdir():
        if not directory.is_dir() or directory.name.startswith("_"):
            continue
        assert directory.name in CHECK_IDS, f"scenarios/{directory.name} has no check"
        expected = json.loads((directory / "expected.json").read_text())
        assert expected["check_id"] == directory.name


def _chart_objects() -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for path in sorted((ROOT / "deploy/helm/eksplain/templates").glob("*role*.yaml")):
        text = re.sub(r"^\s*\{\{-?.*?\}\}\s*$", "", path.read_text(), flags=re.MULTILINE)
        text = re.sub(r"\{\{.*?\}\}", "templated", text)
        objects += [doc for doc in yaml.safe_load_all(text) if doc]
    return objects


def test_chart_grants_only_read_verbs() -> None:
    roles = [obj for obj in _chart_objects() if obj["kind"] in {"Role", "ClusterRole"}]
    assert roles
    for role in roles:
        for rule in role["rules"]:
            assert set(rule["verbs"]) <= READ_VERBS, f"write verb in {role['kind']}: {rule}"
            assert "secrets" not in rule["resources"] and "*" not in rule["resources"]


def test_chart_binds_only_its_own_roles() -> None:
    bindings = [obj for obj in _chart_objects() if obj["kind"].endswith("Binding")]
    assert bindings
    for binding in bindings:
        # A literal name such as "cluster-admin" would bypass the verb test above.
        assert binding["roleRef"]["name"].startswith("templated")


def test_rbac_is_only_in_role_templates() -> None:
    for path in (ROOT / "deploy/helm/eksplain/templates").rglob("*"):
        if path.is_file() and "rbac.authorization.k8s.io" in path.read_text():
            assert "role" in path.name, f"{path.name} is not covered by the RBAC tests"


def test_aws_calls_are_approved_and_read_only() -> None:
    """Finds every AWS operation named in the backend source, called directly or through
    a paginator, and compares the set with ALLOWED_AWS_CALLS."""
    services: set[str] = set()
    names: set[str] = set()
    for path in (ROOT / "backend/src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            method = node.func.attr
            names.add(method)
            if method in {"client", "resource", "get_paginator"} and node.args:
                arg = node.args[0]
                assert isinstance(arg, ast.Constant), f"{path.name}: use a literal in {method}()"
                (names if method == "get_paginator" else services).add(str(arg.value))

    assert services == set(ALLOWED_AWS_CALLS)
    session = botocore.session.get_session()
    for service, allowed in ALLOWED_AWS_CALLS.items():
        operations = {xform_name(op) for op in session.get_service_model(service).operation_names}
        assert names & operations == allowed
        assert all(call.startswith(("describe_", "list_", "get_")) for call in allowed)


@pytest.mark.parametrize("recipe", ["false | tee /dev/null", "false; true"])
def test_make_recipes_do_not_hide_failures(tmp_path: Path, recipe: str) -> None:
    """`make check` pipes every tool through tee, so a lost exit code means a false PASS."""
    extra = tmp_path / "extra.mk"
    extra.write_text(f"probe-ok:\n\t@true | tee /dev/null\nprobe-fail:\n\t@{recipe}\n")

    def make(target: str) -> int:
        command = ["make", "-f", "Makefile", "-f", str(extra), target]
        return subprocess.run(command, cwd=ROOT, capture_output=True, check=False).returncode

    assert make("probe-ok") == 0
    assert make("probe-fail") != 0
