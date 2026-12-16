import io
import zipfile

from fastapi.testclient import TestClient

from app.security.archive import extract_safe_zip_sources


def test_upload_validation_rejects_binary_and_bad_extensions(client: TestClient, auth_headers: dict[str, str]):
    # Unsupported extension
    bad_ext = client.post(
        "/api/analyze/upload",
        headers=auth_headers,
        files={"file": ("malware.exe", b"print('hi')", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Binary bytes disguised as .py
    disguised_bin = client.post(
        "/api/analyze/upload",
        headers=auth_headers,
        files={"file": ("fake.py", b"\x00\x01\x02MZ\x90\x00binary", "text/x-python")},
    )
    assert disguised_bin.status_code == 400
    assert "Binary content" in disguised_bin.json()["detail"]

    # Valid Python upload
    valid = client.post(
        "/api/analyze/upload",
        headers=auth_headers,
        files={"file": ("calc.py", b"def div(a, b):\n    return a / 0\n", "text/x-python")},
    )
    assert valid.status_code == 200
    body = valid.json()
    assert body["filename"] == "calc.py"
    assert body["language"] == "python"
    assert body["total_issues"] >= 1


def test_safe_zip_prevents_path_traversal_and_extracts_valid_project(client: TestClient, auth_headers: dict[str, str]):
    # Path traversal archive must be rejected
    evil_buf = io.BytesIO()
    with zipfile.ZipFile(evil_buf, "w") as zf:
        zf.writestr("../../evil.py", "print('traversal')")
    try:
        extract_safe_zip_sources(evil_buf.getvalue())
        assert False, "Expected ValueError on path traversal entry"
    except ValueError as exc:
        assert "Unsafe archive entry path" in str(exc)

    # Valid multi-file ZIP project
    good_buf = io.BytesIO()
    with zipfile.ZipFile(good_buf, "w") as zf:
        zf.writestr("src/main.py", "def ok(x):\n    return x + 1\n")
        zf.writestr("src/dup_a.py", "def same():\n    return 42\n")
        zf.writestr("src/dup_b.py", "def same():\n    return 42\n")

    resp = client.post(
        "/api/analyze/project",
        headers=auth_headers,
        data={"project_name": "SampleZipApp", "analysis_type": "full", "include_ai": "false"},
        files={"archive": ("project.zip", good_buf.getvalue(), "application/zip")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["files_count"] == 3
    assert any("Duplicate file content" in issue["title"] for issue in data["issues"])
