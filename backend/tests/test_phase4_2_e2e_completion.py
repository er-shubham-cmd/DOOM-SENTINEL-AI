import io
import zipfile
from fastapi.testclient import TestClient

from app.analyzers.repo_intelligence import analyze_repository_intelligence, build_root_cause_report
from app.services.sandbox_runner import reproduce_issue_in_sandbox


def test_js_ts_repo_intelligence_and_honest_execution_support():
    files = [
        (
            "package.json",
            '{"name": "demo-web", "dependencies": {"react": "^18.0.0"}, "devDependencies": {"vitest": "^2.0.0"}}',
            "unknown",
        ),
        (
            "src/api.ts",
            "import axios from 'axios';\nimport { missingFn } from './missing_client';\nexport const x = axios;\n",
            "typescript",
        ),
        (
            "src/api.test.ts",
            "import { describe, expect, it } from 'vitest';\ndescribe('api', () => { it('works', () => expect(1).toBe(1)); });\n",
            "typescript",
        ),
    ]
    intel = analyze_repository_intelligence(files)
    rule_ids = {f.rule_id for f in intel.cross_file_findings}
    assert "REPO-JS-BROKEN-IMPORT" in rule_ids
    assert "REPO-JS-MISSING-DEP" in rule_ids
    assert "Vitest" in intel.frameworks
    assert intel.language_execution_support["typescript"]["static_analysis"] is True
    assert intel.language_execution_support["typescript"]["sandbox_test_execution"] is False

    # Sandbox must honestly report UNSUPPORTED for JS/TS without Python tests
    repro = reproduce_issue_in_sandbox([(fp, code) for fp, code, _ in files], target_file="src/api.ts")
    assert repro.reproduced is False
    assert repro.reproduction_status == "UNSUPPORTED"


def test_python_manifest_dep_and_import_probe_reproduction():
    files = [
        ("requirements.txt", "fastapi>=0.110.0\n", "unknown"),
        ("worker.py", "import httpx\n\ndef crash():\n    return 1 / 0\n\nRES = crash()\n", "python"),
    ]
    intel = analyze_repository_intelligence(files)
    rule_ids = {f.rule_id for f in intel.cross_file_findings}
    assert "REPO-MISSING-DEPENDENCY" in rule_ids

    rca = build_root_cause_report(intel.cross_file_findings[0], intel)
    assert "symptom" in rca and "underlying_cause" in rca and "execution_path" in rca

    # No test_*.py exists, so import probe reproduces the top-level runtime failure inside sandbox
    repro = reproduce_issue_in_sandbox([("worker.py", files[1][1])], target_file="worker.py")
    assert repro.reproduced is True
    assert repro.reproduction_status == "REPRODUCED"
    assert repro.exit_code != 0


def test_complete_e2e_zip_agent_regenerate_apply_rollback_and_history(
    client: TestClient, auth_headers: dict[str, str]
):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "calc.py",
            "def validate(v):\n"
            "    if v == None:\n"
            "        return False\n"
            "    try:\n"
            "        return True\n"
            "    except:\n"
            "        return False\n",
        )
        zf.writestr("helper.py", "from calc import validate\n\ndef run(v):\n    return validate(v)\n")
        zf.writestr(
            "test_calc.py",
            "from helper import run\n\ndef test_valid():\n    assert run(1) is True\n    assert run(None) is False\n",
        )

    # Step 1-3: Ingest ZIP repository
    up_res = client.post(
        "/api/analyze/project",
        headers=auth_headers,
        data={"project_name": "E2E Zip Calc", "analysis_type": "full", "include_ai": "false", "store_source_code": "true"},
        files={"archive": ("calc_repo.zip", buf.getvalue(), "application/zip")},
    )
    assert up_res.status_code == 200, up_res.text
    analysis_id = up_res.json()["id"]
    summary = up_res.json()["summary"]
    assert "pytest" in summary["frameworks"]
    assert "python" in summary["language_execution_support"]

    # Step 4-12: Launch Autonomous Agent on ingested analysis_id
    agent_res = client.post(
        "/api/patches/agent/run",
        headers=auth_headers,
        json={"project_name": "E2E Zip Calc", "analysis_id": analysis_id, "include_ai": False},
    )
    assert agent_res.status_code == 200, agent_res.text
    agent_data = agent_res.json()
    assert agent_data["status"] == "completed"
    assert agent_data["reproduction"]["reproduction_status"] in {"REPRODUCED", "NOT_REPRODUCED"}
    assert agent_data["patches_generated"] >= 1
    exec_id = agent_data["execution_id"]

    patches = client.get(f"/api/patches/?analysis_id={analysis_id}", headers=auth_headers).json()
    assert len(patches) >= 1
    first_patch_id = patches[0]["patch_id"]

    # Regenerate patch after rejection/feedback
    regen_res = client.post(
        "/api/patches/regenerate",
        headers=auth_headers,
        json={"patch_id": first_patch_id, "feedback": "Keep return semantics identical"},
    )
    assert regen_res.status_code == 200, regen_res.text
    new_patch_id = regen_res.json()["patch_id"]
    assert new_patch_id != first_patch_id

    old_detail = client.get(f"/api/patches/{first_patch_id}", headers=auth_headers).json()
    assert old_detail["status"] == "rejected"

    # Verify -> unapproved apply blocked -> approve -> apply -> verified rollback
    ver_res = client.post("/api/patches/verify", headers=auth_headers, json={"patch_id": new_patch_id})
    assert ver_res.status_code == 200
    assert ver_res.json()["status"] == "VERIFIED"

    assert client.post("/api/patches/apply", headers=auth_headers, json={"patch_id": new_patch_id}).status_code == 400
    assert client.post("/api/patches/approve", headers=auth_headers, json={"patch_id": new_patch_id, "approve": True}).status_code == 200

    applied = client.post("/api/patches/apply", headers=auth_headers, json={"patch_id": new_patch_id})
    assert applied.status_code == 200
    assert applied.json()["is_applied"] is True

    rb = client.post("/api/patches/rollback", headers=auth_headers, json={"patch_id": new_patch_id})
    assert rb.status_code == 200
    rb_data = rb.json()
    assert rb_data["status"] == "rolled_back"
    assert rb_data["is_applied"] is False
    assert rb_data["rollback_verified"] is True
    assert rb_data["restored_hash"].startswith("sha256:")

    # Confirm execution history recorded lifecycle events
    exec_detail = client.get(f"/api/patches/agent/history/{exec_id}", headers=auth_headers).json()
    assert "Patch Regeneration" in exec_detail["step_details"]
    assert "Patch Application" in exec_detail["step_details"]
    assert "Patch Rollback" in exec_detail["step_details"]
