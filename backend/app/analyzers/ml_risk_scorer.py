from dataclasses import dataclass
import re
from typing import Dict, List, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression


@dataclass
class MLRiskResult:
    risk_probability: float  # 0.0 to 100.0
    risk_label: str  # Low | Moderate | Elevated | High
    contributing_signals: List[str]
    model_name: str = "ScikitLearn-TFIDF+StructuralRiskClassifier-v1"


_TRAINING_CORPUS: List[Tuple[str, int]] = [
    # Defective / high-risk samples (label = 1)
    ("def auth(u, p): query = f'SELECT * FROM users WHERE u={u}'; cursor.execute(query)", 1),
    ("API_KEY = 'sk-secret-token-123456'; eval(user_input)", 1),
    ("def calc(items=[]): items.append(1); return items", 1),
    ("try:\n    x = 1 / 0\nexcept:\n    pass", 1),
    ("pickle.loads(raw_data); os.system('rm -rf ' + path)", 1),
    ("while True:\n    if flag == True:\n        continue\n    x = undefined_var", 1),
    ("for i in range(n):\n  for j in range(n):\n    for k in range(n):\n      total += a[i][j][k]", 1),
    ("char buf[32]; strcpy(buf, argv[1]); gets(buf);", 1),
    ("int* ptr = (int*)malloc(sizeof(int)*10); ptr[0] = 42; return;", 1),
    ("const html = req.query.msg; el.innerHTML = html; eval(code);", 1),
    ("if (user == null) { System.out.println(user.getName()); }", 1),
    ("Connection conn = DriverManager.getConnection(url, 'admin', 'P@ssword123'); stmt.executeQuery(sql + id);", 1),
    ("hashlib.md5(password.encode()).hexdigest()", 1),
    ("subprocess.Popen(cmd, shell=True)", 1),
    ("package main\nfunc q(db *sql.DB, u string) { row, _ := db.Query(fmt.Sprintf(\"SELECT * FROM users WHERE name='%s'\", u)) }", 1),
    ("package main\nfunc insecureTLS() *tls.Config { return &tls.Config{InsecureSkipVerify: true} }", 1),
    ("<?php\n$id = $_GET['id'];\n$res = $pdo->query(\"SELECT * FROM users WHERE id = $id\");\neval($_POST['code']);\n", 1),
    ("<?php\n$obj = unserialize($_COOKIE['prefs']);\necho $_GET['msg'];\n", 1),
    # Clean / well-structured samples (label = 0)
    ("def add(a: int, b: int) -> int:\n    return a + b", 0),
    ("def safe_divide(a: float, b: float) -> float:\n    if b == 0:\n        raise ValueError('Divisor must be non-zero')\n    return a / b", 0),
    ("cursor.execute('SELECT id, name FROM users WHERE email = ?', (email,))", 0),
    ("with open(path, 'r', encoding='utf-8') as fh:\n    data = json.load(fh)", 0),
    ("import os\napi_key = os.environ.get('API_KEY', '')", 0),
    ("export function sumValues(nums: readonly number[]): number { return nums.reduce((acc, n) => acc + n, 0); }", 0),
    ("const item = items.find((entry) => entry.id === targetId);\nif (!item) throw new Error('Not found');", 0),
    ("std::vector<int> values = {1, 2, 3};\nfor (const int v : values) { sum += v; }", 0),
    ("try (PreparedStatement ps = conn.prepareStatement(\"SELECT * FROM users WHERE id = ?\")) { ps.setInt(1, userId); }", 0),
    ("import secrets\nhashed = hashlib.sha256(token.encode('utf-8')).hexdigest()", 0),
    ("package main\nfunc add(a int, b int) int { return a + b }", 0),
    ("<?php\nfunction safeEcho(string $val): string { return htmlspecialchars($val, ENT_QUOTES, 'UTF-8'); }\n", 0),
]


def _extract_structural_features(code: str) -> Tuple[np.ndarray, List[str]]:
    lines = code.splitlines() or [""]
    line_count = max(1, len(lines))
    max_indent = max((len(line) - len(line.lstrip(" \t")) for line in lines if line.strip()), default=0)

    dangerous_calls = len(
        re.findall(r"\b(eval|exec|system|popen|strcpy|gets|sprintf|loads|innerHTML|shell_exec|passthru|unserialize|InsecureSkipVerify|shell\s*=\s*True)\b", code)
    )
    bare_excepts = len(re.findall(r"except\s*:", code))
    nested_loops = len(re.findall(r"\b(for|while)\b", code))
    hardcoded_secrets = len(
        re.findall(r"(password|secret|api_key|token)\s*=\s*['\"][^'\"]{4,}['\"]", code, re.IGNORECASE)
    )
    sql_concat = len(
        re.findall(r"(SELECT|INSERT|UPDATE|DELETE).*(%s|\+\s*\w+|\{\w+\})", code, re.IGNORECASE)
    )
    todo_or_pass = len(re.findall(r"\b(pass|TODO|FIXME)\b", code))

    features = np.array(
        [
            min(1.0, max_indent / 24.0),
            min(1.0, dangerous_calls / 4.0),
            min(1.0, bare_excepts / 2.0),
            min(1.0, nested_loops / 6.0),
            min(1.0, hardcoded_secrets / 2.0),
            min(1.0, sql_concat / 2.0),
            min(1.0, todo_or_pass / 5.0),
            min(1.0, line_count / 300.0),
        ],
        dtype=float,
    )

    signals: List[str] = []
    if dangerous_calls > 0:
        signals.append(f"Detected {dangerous_calls} high-risk sink call(s)")
    if hardcoded_secrets > 0:
        signals.append("Credential-like string assignment pattern")
    if sql_concat > 0:
        signals.append("String-interpolated SQL construction pattern")
    if bare_excepts > 0:
        signals.append("Broad/bare exception suppression")
    if max_indent >= 16:
        signals.append("Deep block nesting increases defect likelihood")
    if nested_loops >= 3:
        signals.append("Multiple loop constructs increase complexity risk")
    return features, signals


class CodeRiskMLClassifier:
    """CPU-friendly Scikit-learn hybrid TF-IDF + structural risk classifier."""

    def __init__(self) -> None:
        self._vectorizer = TfidfVectorizer(
            token_pattern=r"[A-Za-z_][A-Za-z0-9_]*|==|!=|<=|>=|\+=|->|=>",
            ngram_range=(1, 2),
            max_features=512,
        )
        texts = [item[0] for item in _TRAINING_CORPUS]
        labels = np.array([item[1] for item in _TRAINING_CORPUS], dtype=int)
        tfidf_matrix = self._vectorizer.fit_transform(texts).toarray()
        struct_matrix = np.vstack([_extract_structural_features(text)[0] for text in texts])
        combined = np.hstack([tfidf_matrix, struct_matrix])
        self._clf = LogisticRegression(C=1.5, max_iter=500, random_state=42)
        self._clf.fit(combined, labels)

    def score_code(self, code: str) -> MLRiskResult:
        tfidf_vec = self._vectorizer.transform([code]).toarray()
        struct_vec, signals = _extract_structural_features(code)
        combined = np.hstack([tfidf_vec, struct_vec.reshape(1, -1)])
        prob = float(self._clf.predict_proba(combined)[0][1]) * 100.0
        prob = round(max(1.0, min(99.0, prob)), 1)

        if prob >= 75.0:
            label = "High"
        elif prob >= 50.0:
            label = "Elevated"
        elif prob >= 28.0:
            label = "Moderate"
        else:
            label = "Low"

        if not signals:
            signals.append("Low density of structural/token risk patterns")

        return MLRiskResult(
            risk_probability=prob,
            risk_label=label,
            contributing_signals=signals[:4],
        )


ml_risk_classifier = CodeRiskMLClassifier()
