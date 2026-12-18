import pytest
from fastapi.testclient import TestClient

from app.analyzers.repo_intelligence import analyze_repository_intelligence, build_root_cause_report
from app.models.patch import Patch
from app.services.sandbox_runner import (
    _sanitized_env,
    reproduce_issue_in_sandbox,
    run_sandbox_verification,
)


def test_repo_intelligence_detects_broken_symbol_import_and_circular_dep():
    files = [
        ("a.py", "from b import helper\n\ndef run():\n    return helper()\n", "python"),
        ("b.py", "from a import run\n\ndef other():\n    return 1\n", "python"),
        ("test_a.py", "from a import run\n\ndef test_ok():\n    assert callable(run)\n", "python"),
    ]
    intel = analyze_repository_intelligence(files)
    assert "pytest" in intel.frameworks
    assert "test_a.py" in intel.test_files
    assert "b.py" in intel.dependency_graph["a.py"]
    assert "a.py" in intel.reverse_dependencies["b.py"]

    rule_ids = {f.rule_id for f in intel.cross_file_findings}
    assert "REPO-MISSING-SYMBOL" in rule_ids
    assert "REPO-CIRCULAR-IMPORT" in rule_ids

    rca = build_root_cause_report(intel.cross_file_findings[0], intel)
    assert rca["file_path"] == "a.py"
    assert isinstance(rca["related_files"], list)
    assert rca["underlying_cause"]


def test_sandbox_security_blocks_traversal_and_strips_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk-secret-must-not-leak")
    monkeypatch.setenv("JWT_SECRET_KEY", "jwt-secret-must-not-leak")
    env = _sanitized_env(tmp_path)
    assert "GROQ_API_KEY" not in env
    assert "JWT_SECRET_KEY" not in env

    with pytest.raises(ValueError, match="Unsafe path"):
        reproduce_issue_in_sandbox([("../outside.py", "print(1)\n")])


def test_sandbox_reproduction_and_patch_verification_scenarios():
    # Scenario: logical/runtime bug across related files + test suite reproducing failure
    buggy_repo = [
        ("calc.py", "def divide(a, b):\n    return a / b\n"),
        (
            "test_calc.py",
            "from calc import divide\n\n"
            "def test_divide_normal():\n    assert divide(10, 2) == 5\n\n"
            "def test_divide_zero():\n    assert divide(10, 0) == 0\n",
        ),
    ]
    repro = reproduce_issue_in_sandbox(buggy_repo, target_file="calc.py")
    assert repro.reproduced is True
    assert repro.exit_code != 0

    # Patch that fixes the original bug without regression
    fixed_repo = [
        ("calc.py", "def divide(a, b):\n    if b == 0:\n        return 0\n    return a / b\n"),
        buggy_repo[1],
    ]
    ver_ok = run_sandbox_verification(buggy_repo, fixed_repo)
    assert ver_ok.tests_executed is True
    assert ver_ok.regression_detected is False
    assert ver_ok.pre_patch.failed == 1
    assert ver_ok.post_patch.exit_code == 0
    assert ver_ok.post_patch.passed == 2

    # Patch that introduces a regression (breaks test_divide_normal)
    regressed_repo = [
        ("calc.py", "def divide(a, b):\n    return 0\n"),
        buggy_repo[1],
    ]
    ver_reg = run_sandbox_verification(buggy_repo, regressed_repo)
    assert ver_reg.tests_executed is True
    assert ver_reg.regression_detected is True
    assert "test_calc.py::test_divide_normal" in ver_reg.newly_failing_tests


def test_api_agent_workflow_verify_approve_apply_and_rollback(client: TestClient, auth_headers: dict[str, str], db_session):
    # Multi-file repository with syntax/runtime/import issues + unit test
    payload = {
        "project_name": "Tier3 Demo Repo",
        "include_ai": False,
        "store_source_code": True,
        "files": [
            {
                "file_path": "app.py",
                "language": "python",
                "code": (
                    "from helpers import missing_fn\n\n"
                    "def check(val):\n"
                    "    if val == None:\n"
                    "        return False\n"
                    "    try:\n"
                    "        return True\n"
                    "    except:\n"
                    "        return False\n"
                ),
            },
            {
                "file_path": "helpers.py",
                "language": "python",
                "code": "def valid_helper():\n    return 1\n",
            },
            {
                "file_path": "test_app.py",
                "language": "python",
                "code": (
                    "from helpers import valid_helper\n\n"
                    "def test_valid_helper():\n"
                    "    assert valid_helper() == 1\n"
                ),
            },
        ],
    }

    run_res = client.post("/api/patches/agent/run", headers=auth_headers, json=payload)
    assert run_res.status_code == 200, run_res.text
    run_data = run_res.json()
    assert run_data["status"] == "completed"
    assert run_data["total_issues_detected"] >= 2
    assert "pytest" in run_data["frameworks"]
    assert len(run_data["root_cause_reports"]) >= 1
    assert "reproduction" in run_data
    assert run_data["patches_generated"] >= 1

    analysis_id = run_data["analysis_id"]
    patches_res = client.get(f"/api/patches/?analysis_id={analysis_id}", headers=auth_headers)
    assert patches_res.status_code == 200
    patches = patches_res.json()
    assert len(patches) >= 1
    patch_id = patches[0]["patch_id"]

    # Patch must NOT be auto-applied before user approval
    assert patches[0]["is_approved"] is False
    assert patches[0]["is_applied"] is False

    # Unapproved patch cannot be applied
    unapproved_apply = client.post("/api/patches/apply", headers=auth_headers, json={"patch_id": patch_id})
    assert unapproved_apply.status_code == 400

    # Approve, then apply
    app_res = client.post("/api/patches/approve", headers=auth_headers, json={"patch_id": patch_id, "approve": True})
    assert app_res.status_code == 200
    assert app_res.json()["is_approved"] is True

    apply_res = client.post("/api/patches/apply", headers=auth_headers, json={"patch_id": patch_id})
    assert apply_res.status_code == 200
    assert apply_res.json()["is_applied"] is True
    assert apply_res.json()["status"] == "applied"

    # Rollback restores state
    rb_res = client.post("/api/patches/rollback", headers=auth_headers, json={"patch_id": patch_id})
    assert rb_res.status_code == 200
    assert rb_res.json()["status"] == "rolled_back"
    assert rb_res.json()["is_applied"] is False
    assert rb_res.json()["is_approved"] is False

    # Verify a broken-syntax patch fails verification and cannot be applied
    patch_row = db_session.query(Patch).filter(Patch.id == patch_id).first()
    assert patch_row is not None
    patch_row.suggested_code = "def broken(:\n"
    patch_row.is_approved = True
    db_session.commit()

    ver_fail = client.post("/api/patches/verify", headers=auth_headers, json={"patch_id": patch_id})
    assert ver_fail.status_code == 200
    assert ver_fail.json()["status"] == "FAILED"
    assert ver_fail.json()["syntax_valid"] is False

    blocked_apply = client.post("/api/patches/apply", headers=auth_headers, json={"patch_id": patch_id})
    assert blocked_apply.status_code == 400
