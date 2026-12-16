from fastapi.testclient import TestClient


def test_security_performance_testgen_and_reports_workflow(client: TestClient, auth_headers: dict[str, str]):
    vulnerable_code = '''
import hashlib
SECRET_KEY = "hardcoded-super-secret-value"

def lookup_items(cursor, user_id, matrix):
    pw = hashlib.md5(user_id.encode()).hexdigest()
    cursor.execute(f"SELECT * FROM items WHERE owner = '{user_id}'")
    total = 0
    for i in range(len(matrix)):
        for j in range(len(matrix)):
            total += matrix[i][j]
    return total, pw
'''
    # Security scan
    sec = client.post(
        "/api/security/scan",
        headers=auth_headers,
        json={"code": vulnerable_code, "language": "python", "filename": "vuln.py"},
    )
    assert sec.status_code == 200
    sec_data = sec.json()
    assert sec_data["risk_level"] == "Critical"
    categories = {f["category"] for f in sec_data["findings"]}
    assert "Hardcoded Credentials" in categories
    assert "SQL Injection Risks" in categories
    assert "Weak Cryptographic Practices" in categories

    # Performance analysis
    perf = client.post(
        "/api/performance/analyze",
        headers=auth_headers,
        json={"code": vulnerable_code, "language": "python", "filename": "vuln.py"},
    )
    assert perf.status_code == 200
    perf_data = perf.json()
    assert perf_data["complexity"]["max_loop_nesting"] == 2
    assert perf_data["benchmark_executed"] is False
    assert len(perf_data["findings"]) >= 1

    # Automated test generation
    tgen = client.post(
        "/api/tests/generate",
        headers=auth_headers,
        json={"code": vulnerable_code, "language": "python", "filename": "vuln.py", "target_function": "lookup_items"},
    )
    assert tgen.status_code == 200
    tgen_data = tgen.json()
    assert tgen_data["framework"] == "pytest"
    assert len(tgen_data["cases"]) == 6
    assert "def test_lookup_items_normal_case" in tgen_data["test_code"]

    # Full analysis -> Report JSON & PDF download -> Dashboard stats -> History cleanup
    ana = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={"code": vulnerable_code, "language": "python", "filename": "vuln.py", "project_name": "AuditProj"},
    )
    assert ana.status_code == 200
    analysis_id = ana.json()["id"]
    first_issue_id = ana.json()["issues"][0]["id"]

    # Mark an issue resolved
    resolve_resp = client.patch(
        f"/api/bugs/issues/{first_issue_id}/resolve",
        headers=auth_headers,
        json={"is_resolved": True},
    )
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["is_resolved"] is True

    # Dashboard reflects real DB counts
    stats = client.get("/api/dashboard/stats", headers=auth_headers)
    assert stats.status_code == 200
    s = stats.json()
    assert s["total_analyses"] == 1
    assert s["resolved_issues"] == 1
    assert s["total_detected_issues"] == ana.json()["total_issues"]

    # Report JSON & PDF download
    rep = client.get(f"/api/reports/{analysis_id}", headers=auth_headers)
    assert rep.status_code == 200
    assert rep.json()["project_name"] == "AuditProj"

    pdf_resp = client.get(f"/api/reports/{analysis_id}/download?format=pdf", headers=auth_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    json_resp = client.get(f"/api/reports/{analysis_id}/download?format=json", headers=auth_headers)
    assert json_resp.status_code == 200
    assert b"AuditProj" in json_resp.content

    # History search & delete
    hist = client.get("/api/history?search=vuln", headers=auth_headers)
    assert hist.status_code == 200
    assert hist.json()["total"] == 1

    del_resp = client.delete(f"/api/history/{analysis_id}", headers=auth_headers)
    assert del_resp.status_code == 200
    assert client.get("/api/history", headers=auth_headers).json()["total"] == 0
