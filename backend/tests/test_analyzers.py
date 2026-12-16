from app.analyzers.pipeline import analyze_single_file


def test_python_buggy_vs_clean_and_no_duplicates():
    buggy_py = '''
def bad_func(items=[]):
    unused_val = 123
    try:
        x = 10 / 0
    except:
        pass
    return items
'''
    res = analyze_single_file(buggy_py, filename="buggy.py", language="python", run_external=False)
    assert res.syntax_valid is True
    titles = [f.title for f in res.findings]
    categories = {f.category for f in res.findings}

    assert "Runtime Error Risks" in categories
    assert "Unused Variables" in categories
    assert "Potential Exception Handling Problems" in categories
    assert any("Mutable default" in t for t in titles)
    assert any("zero" in t.lower() for t in titles)
    # Ensure no exact duplicate title/line pairs
    keys = [(f.file_path, f.line_number, f.title) for f in res.findings]
    assert len(keys) == len(set(keys))

    clean_py = '''
def add_numbers(a: int, b: int) -> int:
    """Return sum of two integers."""
    return a + b
'''
    clean_res = analyze_single_file(clean_py, filename="clean.py", language="python", run_external=False)
    assert clean_res.syntax_valid is True
    assert len(clean_res.findings) == 0
    assert clean_res.quality_score == 100.0


def test_python_syntax_error_and_infinite_loop():
    broken = "def broken(\n    return 1\n"
    res = analyze_single_file(broken, filename="broken.py", language="python", run_external=False)
    assert res.syntax_valid is False
    assert any(f.category == "Syntax Errors" and f.severity == "Critical" for f in res.findings)

    inf_loop = "def spin():\n    while True:\n        x = 1\n"
    inf_res = analyze_single_file(inf_loop, filename="spin.py", language="python", run_external=False)
    assert any(f.category == "Infinite Loop Risks" for f in inf_res.findings)


def test_javascript_typescript_java_c_cpp_analyzers():
    js_code = "var a = 1;\nif (a == '1') { el.innerHTML = a; eval(a); }\n"
    js_res = analyze_single_file(js_code, filename="app.js", language="javascript", run_external=False)
    assert any("eval" in f.title.lower() for f in js_res.findings)
    assert any("Loose equality" in f.title for f in js_res.findings)

    java_code = '''
public class Repo {
    public boolean isAdmin(String role) {
        if (role == "admin") return true;
        return false;
    }
}
'''
    java_res = analyze_single_file(java_code, filename="Repo.java", language="java", run_external=False)
    assert any("String compared" in f.title for f in java_res.findings)

    c_code = '''
#include <stdio.h>
#include <stdlib.h>
void f(char *s) {
    char buf[8];
    gets(buf);
    printf(s);
    int *p = (int*)malloc(16);
    *p = 1;
}
'''
    c_res = analyze_single_file(c_code, filename="parser.c", language="c", run_external=False)
    cats = {f.category for f in c_res.findings}
    assert "Memory Management Risks" in cats
    assert "Security Vulnerability" in cats
