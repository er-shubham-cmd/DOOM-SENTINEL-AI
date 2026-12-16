import pytest
from fastapi.testclient import TestClient


SAMPLES = {
    "python": {
        "filename": "auth.py",
        "buggy": (
            "import hashlib\n"
            "API_KEY = 'sk-test-secret-999999'\n"
            "def auth(cur, user, pw, cache=[]):\n"
            "    h = hashlib.md5(pw.encode()).hexdigest()\n"
            "    cur.execute(f\"SELECT * FROM users WHERE u='{user}'\")\n"
            "    try:\n"
            "        x = 1 / 0\n"
            "    except:\n"
            "        pass\n"
            "    return cache\n"
        ),
        "clean": "def add(a: int, b: int) -> int:\n    return a + b\n",
        "expected_framework": "pytest",
    },
    "c": {
        "filename": "parser.c",
        "buggy": (
            "#include <stdio.h>\n"
            "#include <stdlib.h>\n"
            "void parse(char *msg) {\n"
            "    char buf[16];\n"
            "    gets(buf);\n"
            "    printf(msg);\n"
            "    int *p = (int*)malloc(sizeof(int) * 4);\n"
            "    *p = 1;\n"
            "}\n"
        ),
        "clean": "#include <stdio.h>\nint add(int a, int b) {\n    return a + b;\n}\n",
        "expected_framework": "GoogleTest / assert.h",
    },
    "cpp": {
        "filename": "processor.cpp",
        "buggy": (
            "#include <iostream>\n"
            "#include <cstring>\n"
            "#include <cstdlib>\n"
            "void process(const char* in) {\n"
            "    char buf[16];\n"
            "    strcpy(buf, in);\n"
            "    int* p = (int*)malloc(sizeof(int) * 4);\n"
            "    if (p[0] = 5) {\n"
            "        std::cout << buf;\n"
            "    }\n"
            "}\n"
        ),
        "clean": "#include <iostream>\nint square(int x) {\n    return x * x;\n}\n",
        "expected_framework": "GoogleTest / assert.h",
    },
    "java": {
        "filename": "Repo.java",
        "buggy": (
            "import java.sql.*;\n"
            "public class Repo {\n"
            "    private static final String DB_PASS = \"AdminPass123!\";\n"
            "    public String find(Connection c, String u) {\n"
            "        try {\n"
            "            Statement s = c.createStatement();\n"
            "            s.executeQuery(\"SELECT * FROM users WHERE u='\" + u + \"'\");\n"
            "            if (u == \"admin\") return \"root\";\n"
            "        } catch (Exception e) {}\n"
            "        return null;\n"
            "    }\n"
            "}\n"
        ),
        "clean": "public class MathUtil {\n    public int add(int a, int b) {\n        return a + b;\n    }\n}\n",
        "expected_framework": "JUnit 5",
    },
    "javascript": {
        "filename": "handler.js",
        "buggy": (
            "var token = 'hardcoded_token_value_123';\n"
            "function render(input, el) {\n"
            "  const unusedVal = 10;\n"
            "  if (input == null) return '';\n"
            "  el.innerHTML = input;\n"
            "  try { return eval(input); } catch (e) {}\n"
            "}\n"
        ),
        "clean": "export function multiply(a, b) {\n  return a * b;\n}\n",
        "expected_framework": "vitest / jest",
    },
    "typescript": {
        "filename": "service.ts",
        "buggy": (
            "export function scanItems(items: string[], target: string) {\n"
            "  const unusedCount = items.length;\n"
            "  for (let i = 0; i < items.length; i++) {\n"
            "    for (let j = 0; j < items.length; j++) {\n"
            "      if (items[i] == target) return i;\n"
            "    }\n"
            "  }\n"
            "  return -1;\n"
            "}\n"
        ),
        "clean": "export function addNumbers(a: number, b: number): number {\n  return a + b;\n}\n",
        "expected_framework": "vitest / jest",
    },
    "go": {
        "filename": "main.go",
        "buggy": (
            "package main\n"
            "import (\n"
            "    \"crypto/tls\"\n"
            "    \"fmt\"\n"
            "    \"os\"\n"
            ")\n"
            "func runTask(items []string, user string) {\n"
            "    unusedVar := 1\n"
            "    cfg := &tls.Config{InsecureSkipVerify: true}\n"
            "    _ = cfg\n"
            "    for _, p := range items {\n"
            "        f, _ := os.Open(p)\n"
            "        defer f.Close()\n"
            "    }\n"
            "    q := fmt.Sprintf(\"SELECT * FROM users WHERE name='%s'\", user)\n"
            "    _ = q\n"
            "}\n"
        ),
        "clean": "package main\n\nfunc add(a int, b int) int {\n\treturn a + b\n}\n",
        "expected_framework": "Go testing",
    },
    "php": {
        "filename": "auth.php",
        "buggy": (
            "<?php\n"
            "$db_pass = 'HardcodedPhpPass123!';\n"
            "function loginUser($pdo, $id) {\n"
            "    $res = $pdo->query(\"SELECT * FROM users WHERE id = $id\");\n"
            "    echo $_GET['name'];\n"
            "    $hash = md5($id);\n"
            "    if ($hash == '0') {\n"
            "        eval($_POST['cmd']);\n"
            "    }\n"
            "    return $res;\n"
            "}\n"
        ),
        "clean": "<?php\nfunction sumTwo(int $a, int $b): int {\n    return $a + $b;\n}\n",
        "expected_framework": "PHPUnit",
    },
}


@pytest.mark.parametrize("lang", list(SAMPLES.keys()))
def test_all_8_languages_end_to_end(client: TestClient, auth_headers: dict[str, str], lang: str):
    cfg = SAMPLES[lang]

    # 1. Buggy code detection + auto language detection
    buggy_resp = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={"code": cfg["buggy"], "language": "auto", "filename": cfg["filename"], "include_ai": False},
    )
    assert buggy_resp.status_code == 200, buggy_resp.text
    buggy_data = buggy_resp.json()
    assert buggy_data["language"] == lang
    assert buggy_data["total_issues"] >= 2
    assert buggy_data["quality_score"] < 95.0

    # 2. Clean code comparison
    clean_resp = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={"code": cfg["clean"], "language": lang, "filename": cfg["filename"], "include_ai": False},
    )
    assert clean_resp.status_code == 200, clean_resp.text
    clean_data = clean_resp.json()
    assert clean_data["language"] == lang
    assert clean_data["critical_count"] == 0
    assert clean_data["quality_score"] > buggy_data["quality_score"]

    # 3. Performance & Test Generation
    perf_resp = client.post(
        "/api/performance/analyze",
        headers=auth_headers,
        json={"code": cfg["buggy"], "language": lang, "filename": cfg["filename"]},
    )
    assert perf_resp.status_code == 200

    tgen_resp = client.post(
        "/api/tests/generate",
        headers=auth_headers,
        json={"code": cfg["clean"], "language": lang, "filename": cfg["filename"]},
    )
    assert tgen_resp.status_code == 200
    tgen_data = tgen_resp.json()
    assert tgen_data["framework"] == cfg["expected_framework"]
    assert len(tgen_data["cases"]) == 6

    # 4. Report generation
    rep_resp = client.get(f"/api/reports/{buggy_data['id']}", headers=auth_headers)
    assert rep_resp.status_code == 200
    assert rep_resp.json()["language"] == lang
