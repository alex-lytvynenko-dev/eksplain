"""Repository rules that no single check's tests would notice being broken: every check
is complete, and eksplain stays read-only towards Kubernetes and AWS."""

from __future__ import annotations

import ast
import json
import os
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

# Adding a call here also means adding its IAM permission to deploy/iam/ and the README.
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


def test_iam_policy_matches_the_aws_calls() -> None:
    """The policy file users apply grants what the collector calls, and nothing more."""
    policy = json.loads((ROOT / "deploy/iam/eksplain-readonly-policy.json").read_text())
    granted = {action for statement in policy["Statement"] for action in statement["Action"]}
    called = {
        f"{service}:{''.join(part.title() for part in call.split('_'))}"
        for service, calls in ALLOWED_AWS_CALLS.items()
        for call in calls
    }
    assert granted == called
    assert {statement["Effect"] for statement in policy["Statement"]} == {"Allow"}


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


def test_deploy_scripts_never_clean_up_the_whole_host() -> None:
    """The lab host also runs services that are not part of eksplain."""
    for path in [ROOT / "Makefile", *(ROOT / "deploy").rglob("*.sh")]:
        code = [line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")]
        assert not re.search(r"\bprune\b", "\n".join(code)), f"host-wide cleanup in {path.name}"


_DOCKER_IMAGES = ["eksplain:new", "eksplain:build", "eksplain:local", "eksplain:<none>", "bot:1"]
_K3S_IMAGES = [
    "docker.io/library/eksplain:new",
    "docker.io/library/eksplain:local",
    "docker.io/library/eksplain-other:1",
    "docker.io/rancher/mirrored-pause:3.6",
    "sha256:0123456789ab",
]


@pytest.mark.parametrize(
    ("keep", "removed"),
    [
        (
            "new",
            [
                "docker image rm eksplain:build",
                "docker image rm eksplain:local",
                "sudo k3s crictl rmi docker.io/library/eksplain:local",
            ],
        ),
        ("missing", []),
    ],
)
def test_deploy_removes_only_old_eksplain_images(
    tmp_path: Path, keep: str, removed: list[str]
) -> None:
    (tmp_path / "docker.txt").write_text("\n".join(_DOCKER_IMAGES) + "\n")
    (tmp_path / "k3s.txt").write_text("\n".join(_K3S_IMAGES) + "\n")
    (tmp_path / "calls.txt").touch()
    ssh = tmp_path / "ssh"
    ssh.write_text(
        "#!/bin/bash\n"
        f"cd '{tmp_path}'\n"
        'command="${!#}"\n'
        'case "$command" in\n'
        '  "docker image ls "*) cat docker.txt ;;\n'
        '  "sudo k3s ctr images ls "*) cat k3s.txt ;;\n'
        '  *) echo "$command" >>calls.txt ;;\n'
        "esac\n"
    )
    ssh.chmod(0o755)
    subprocess.run(
        ["/bin/bash", str(ROOT / "deploy/remove_old_images.sh"), "stub-host", keep],
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        capture_output=True,
        check=True,
    )
    assert (tmp_path / "calls.txt").read_text().splitlines() == removed
