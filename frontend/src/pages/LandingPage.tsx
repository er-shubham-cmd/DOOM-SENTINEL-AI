import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  Bug,
  CheckCircle2,
  ChevronDown,
  Code2,
  FileCheck2,
  FlaskConical,
  Lock,
  MessageSquareCode,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wand2,
} from "lucide-react";
import { Badge, Button, Card } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";

const PREVIEW_BUGGY = `def fetch_account(cursor, user_id):
    # Vulnerable to SQL injection & broad except
    query = f"SELECT * FROM accounts WHERE id = {user_id}"
    try:
        cursor.execute(query)
        return cursor.fetchone()
    except:
        return None`;

const PREVIEW_FIXED = `def fetch_account(cursor, user_id: int):
    # Parameterized query + explicit exception handling
    query = "SELECT id, username, role FROM accounts WHERE id = ?"
    try:
        cursor.execute(query, (user_id,))
        return cursor.fetchone()
    except Exception as exc:
        raise RuntimeError(f"Account lookup failed: {exc}") from exc`;

const FEATURES = [
  {
    icon: Code2,
    title: "Repository Analyzer",
    desc: "Upload full project ZIPs and understand directory structure, languages, dependencies, and cross-file relationships before analysis.",
  },
  {
    icon: Bug,
    title: "Autonomous Bug Auditor",
    desc: "Detects syntax, logic, runtime, security, and cross-file integration bugs across 8 languages — separating confirmed findings from AI suspicions.",
  },
  {
    icon: ShieldAlert,
    title: "Root Cause Analysis",
    desc: "Traces each finding to its responsible function or module, examines related files, and explains consequences and the best fix.",
  },
  {
    icon: Wand2,
    title: "AI Patch Generator",
    desc: "Generates corrected code with side-by-side diffs, explains every change, and lets you approve or reject patches before any file is touched.",
  },
  {
    icon: FlaskConical,
    title: "Automated Test Runner",
    desc: "Inspects existing tests, generates new ones, and runs them in an isolated sandbox to reproduce bugs and verify fixes.",
  },
  {
    icon: ShieldCheck,
    title: "Verified Patch Report",
    desc: "Confirms patches with explicit statuses: VERIFIED, FAILED, PARTIALLY VERIFIED, or NOT VERIFIED — never trusting AI output alone.",
  },
];

const STEPS = [
  "Upload source files, ZIP projects, or paste code directly.",
  "Select your programming language and analysis scope.",
  "Run the 4-layer static, security, ML, and AI pipeline.",
  "Explore confirmed static findings vs contextual AI suspicions.",
  "Review validated code fixes in the side-by-side diff viewer.",
  "Download structured JSON or PDF analysis reports.",
];

const FAQS = [
  {
    q: "Does DOOM SENTINEL AI execute my uploaded code on the backend server?",
    a: "No. Uploaded source code and ZIP archives are analyzed statically using AST parsers, linters, compilers in syntax-only mode, pattern detectors, and optional LLM API calls. Arbitrary uploaded code is never executed on the main backend server.",
  },
  {
    q: "Can I run analyses without an external LLM API key?",
    a: "Yes. Layer 1 (AST, Ruff, Pylint, Bandit, structural analyzers), Layer 2 (defensive security & complexity rules), and Layer 3A (Scikit-learn ML risk classifier) run completely locally without any external API key.",
  },
  {
    q: "How are AI-generated suggestions separated from verified static bugs?",
    a: "Every issue records its detection_source (`compiler_diagnostic`, `static_analyzer`, `pattern_detector`, `ml_classifier`, or `ai_suspicion`) and post-fix edits are re-checked by static analyzers before reporting validation status.",
  },
  {
    q: "Is my source code stored in the database by default?",
    a: "No. Source code persistence is opt-in via your privacy setting (`store_source_code`). By default, only a SHA-256 reference fingerprint and issue metadata are saved.",
  },
];

export function LandingPage() {
  const { user } = useAuth();
  const [previewTab, setPreviewTab] = useState<"buggy" | "fixed">("buggy");
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  return (
    <div className="min-h-screen bg-canvas text-slate-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-40 border-b border-border bg-canvas/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-accentBlue/30 bg-accentBlue/15 text-accentCyan">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <span className="text-base font-bold tracking-tight text-slate-50">
                DOOM SENTINEL AI
              </span>
            </div>
          </div>

          <nav className="hidden items-center gap-6 text-sm text-slate-300 md:flex">
            <a href="#features" className="hover:text-accentCyan transition-colors">
              Features
            </a>
            <a href="#how-it-works" className="hover:text-accentCyan transition-colors">
              How It Works
            </a>
            <a href="#languages" className="hover:text-accentCyan transition-colors">
              Languages
            </a>
            <a href="#faq" className="hover:text-accentCyan transition-colors">
              FAQ
            </a>
          </nav>

          <div className="flex items-center gap-3">
            {user ? (
              <Link to="/dashboard/analyzer">
                <Button size="sm">Open Workspace</Button>
              </Link>
            ) : (
              <>
                <Link to="/auth">
                  <Button variant="ghost" size="sm">
                    Sign In
                  </Button>
                </Link>
                <Link to="/auth?mode=register">
                  <Button size="sm">Get Started</Button>
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-20">
        <div className="grid items-center gap-10 lg:grid-cols-12">
          <div className="lg:col-span-6 space-y-6">
            <Badge className="border-accentCyan/30 bg-accentCyan/10 text-accentCyan">
              <Sparkles className="mr-1.5 h-3.5 w-3.5" />
              Write Better Code. Detect Bugs Earlier. Build Smarter Software.
            </Badge>

            <h1 className="text-4xl font-bold tracking-tight text-slate-50 sm:text-5xl">
              Autonomous Repository Audit & Verified Patches
            </h1>

            <p className="text-base leading-relaxed text-slate-300 sm:text-lg">
              Detect bugs across entire repositories, trace root causes, generate verified code
              patches, run automated tests, and confirm reliability — before a single line reaches
              production.
            </p>

            <div className="flex flex-wrap gap-3 pt-2">
              <Link to={user ? "/dashboard/analyzer" : "/auth"}>
                <Button size="lg">
                  Analyze Your Code <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <a href="#features">
                <Button variant="outline" size="lg">
                  Explore Features
                </Button>
              </a>
            </div>

            <div className="grid grid-cols-3 gap-4 border-t border-border pt-6 text-xs text-slate-400">
              <div>
                <p className="font-semibold text-slate-100">4-Layer Hybrid</p>
                <p>Static + Pattern + ML + AI</p>
              </div>
              <div>
                <p className="font-semibold text-slate-100">8 Languages</p>
                <p>Python, C, C++, Java, JS, TS, Go, PHP</p>
              </div>
              <div>
                <p className="font-semibold text-slate-100">Zero Lock-In</p>
                <p>Works offline or with LLM keys</p>
              </div>
            </div>
          </div>

          {/* Interactive Code Preview */}
          <div className="lg:col-span-6">
            <Card className="overflow-hidden border-slate-700/80 shadow-2xl shadow-blue-950/30">
              <div className="flex items-center justify-between border-b border-border bg-panel px-4 py-3">
                <div className="flex items-center gap-2">
                  <Code2 className="h-4 w-4 text-accentCyan" />
                  <span className="font-mono text-xs text-slate-200">account_repo.py</span>
                </div>
                <div className="flex gap-1.5">
                  <button
                    onClick={() => setPreviewTab("buggy")}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      previewTab === "buggy"
                        ? "bg-red-500/20 text-red-300 border border-red-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Detected Issues (2)
                  </button>
                  <button
                    onClick={() => setPreviewTab("fixed")}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      previewTab === "fixed"
                        ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Validated Fix
                  </button>
                </div>
              </div>

              <pre className="overflow-x-auto bg-canvas p-4 font-mono text-xs leading-6 text-slate-200">
                {previewTab === "buggy" ? PREVIEW_BUGGY : PREVIEW_FIXED}
              </pre>

              <div className="border-t border-border bg-panel/60 p-4 space-y-2 text-xs">
                {previewTab === "buggy" ? (
                  <>
                    <div className="flex items-center justify-between rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-red-300">
                      <span>Line 3 • Critical • SQL Injection via f-string</span>
                      <Badge className="border-red-500/30 bg-red-500/20 text-red-300">CWE-89</Badge>
                    </div>
                    <div className="flex items-center justify-between rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-amber-300">
                      <span>Line 7 • High • Bare except: masks system errors</span>
                      <Badge className="border-amber-500/30 bg-amber-500/20 text-amber-300">
                        AST-BARE-EXCEPT
                      </Badge>
                    </div>
                  </>
                ) : (
                  <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-emerald-300">
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    <span>
                      Post-fix static validation passed: 0 SQL injection findings, explicit exception
                      handling, syntax valid.
                    </span>
                  </div>
                )}
              </div>
            </Card>
          </div>
        </div>
      </section>

      {/* Feature Sections */}
      <section id="features" className="border-t border-border bg-surface/40 py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="max-w-2xl">
            <h2 className="text-2xl font-bold text-slate-50 sm:text-3xl">
              End-to-End Engineering Intelligence
            </h2>
            <p className="mt-2 text-sm text-slate-400">
              Every module in DOOM SENTINEL AI connects to real backend static analyzers, security
              rules, ML scoring, and optional LLM reasoning.
            </p>
          </div>

          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => {
              const Icon = f.icon;
              return (
                <Card key={f.title} className="p-6 hover:border-accentBlue/40 transition-colors">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-accentBlue/30 bg-accentBlue/10 text-accentCyan">
                    <Icon className="h-5 w-5" />
                  </div>
                  <h3 className="mt-4 text-base font-semibold text-slate-100">{f.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-400">{f.desc}</p>
                </Card>
              );
            })}
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section id="how-it-works" className="border-t border-border py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <h2 className="text-2xl font-bold text-slate-50 sm:text-3xl">How It Works</h2>
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {STEPS.map((text, idx) => (
              <Card key={idx} className="p-5 flex items-start gap-4">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accentViolet/15 border border-accentViolet/30 font-mono text-xs font-bold text-violet-300">
                  0{idx + 1}
                </span>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Step {idx + 1}
                  </p>
                  <p className="mt-1 text-sm text-slate-200">{text}</p>
                </div>
              </Card>
            ))}
          </div>
        </div>
      </section>

      {/* Supported Languages & Stack */}
      <section id="languages" className="border-t border-border bg-surface/40 py-16">
        <div className="mx-auto grid max-w-7xl gap-8 px-4 sm:px-6 lg:grid-cols-2">
          <Card className="p-6">
            <h3 className="text-lg font-bold text-slate-50">Supported Languages & Analyzers</h3>
            <p className="mt-1 text-xs text-slate-400">
              Honest capability disclosure — external compiler checks activate automatically when host
              compilers are installed, with deterministic structural & security fallbacks always active.
            </p>
            <div className="mt-5 space-y-3 text-sm">
              {[
                ["Python (.py)", "Python AST, Ruff, Pylint, Bandit, Scikit-learn ML + AI"],
                ["JavaScript (.js, .jsx)", "Structural delimiter/pattern/XSS checks + ESLint"],
                ["TypeScript (.ts, .tsx)", "Structural/type pattern checks + tsc compiler"],
                ["Java (.java)", "Structural/JDBC/NPE checks + javac diagnostics (when JDK installed)"],
                ["C / C++ (.c, .h, .cpp, .hpp)", "Memory/buffer/UB checks + gcc/g++/clang (when installed)"],
                ["Go (.go)", "Structural/defer-in-loop/TLS/error checks + go vet (when Go installed)"],
                ["PHP (.php)", "Structural/SQLi/XSS/RCE/unserialize checks + php -l (when PHP installed)"],
              ].map(([lang, detail]) => (
                <div key={lang} className="rounded-lg border border-border bg-canvas/70 px-4 py-3">
                  <p className="font-semibold text-accentCyan">{lang}</p>
                  <p className="mt-0.5 text-xs text-slate-300">{detail}</p>
                </div>
              ))}
            </div>
          </Card>

          <Card className="p-6 space-y-5">
            <div>
              <h3 className="text-lg font-bold text-slate-50">Technology Stack & Architecture</h3>
              <p className="mt-1 text-xs text-slate-400">
                Built with production modular architecture suitable for cloud deployment.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              {[
                ["Frontend", "React, TypeScript, Vite, Tailwind, Monaco Editor, Recharts, TanStack Query"],
                ["Backend", "Python, FastAPI, Pydantic, SQLAlchemy, Alembic Migrations"],
                ["Static & ML", "Python AST, Ruff, Pylint, Bandit, Scikit-learn TF-IDF + Structural Risk"],
                ["AI Adapters", "Provider-independent adapter: Gemini, OpenAI, Anthropic, Ollama, Offline"],
                ["Auth & Security", "Argon2id hashing, JWT revocation on logout, Zip-Slip safe archive extractor"],
                ["Reports & DB", "SQLite (local) / PostgreSQL (prod), ReportLab PDF + JSON downloads"],
              ].map(([k, v]) => (
                <div key={k} className="rounded-lg border border-border bg-canvas/70 p-3">
                  <p className="font-semibold text-slate-100">{k}</p>
                  <p className="mt-1 text-slate-400">{v}</p>
                </div>
              ))}
            </div>

            <div className="rounded-lg border border-border bg-panel/60 p-4 text-xs text-slate-300">
              <div className="flex items-center gap-2 font-semibold text-slate-100">
                <Lock className="h-4 w-4 text-accentCyan" /> About the Project
              </div>
              <p className="mt-1.5 leading-relaxed text-slate-400">
                DOOM SENTINEL AI bridges compiler/static rigor with contextual AI explanations.
                Instead of trusting unverified LLM claims, every suggested fix is re-checked against
                static analyzers and clearly distinguishes confirmed diagnostics from AI suspicions.
              </p>
            </div>
          </Card>
        </div>
      </section>

      {/* FAQ */}
      <section id="faq" className="border-t border-border py-16">
        <div className="mx-auto max-w-4xl px-4 sm:px-6">
          <h2 className="text-2xl font-bold text-slate-50">Frequently Asked Questions</h2>
          <div className="mt-6 space-y-3">
            {FAQS.map((item, idx) => (
              <Card key={item.q} className="overflow-hidden">
                <button
                  onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                  className="flex w-full items-center justify-between px-5 py-4 text-left text-sm font-medium text-slate-100"
                >
                  <span>{item.q}</span>
                  <ChevronDown
                    className={`h-4 w-4 text-slate-400 transition-transform ${
                      openFaq === idx ? "rotate-180" : ""
                    }`}
                  />
                </button>
                {openFaq === idx && (
                  <div className="border-t border-border px-5 py-3 text-xs leading-relaxed text-slate-300">
                    {item.a}
                  </div>
                )}
              </Card>
            ))}
          </div>
        </div>
      </section>

      <footer className="border-t border-border bg-surface/60 py-8">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 text-xs text-slate-400 sm:px-6">
          <div className="flex items-center gap-2">
            <FileCheck2 className="h-4 w-4 text-accentCyan" />
            <span>DOOM SENTINEL AI — Detect. Analyze. Repair. Verify.</span>
          </div>
          <div className="flex gap-4">
            <Link to="/auth" className="hover:text-slate-200">
              Sign In
            </Link>
            <Link to="/dashboard/analyzer" className="hover:text-slate-200">
              Analyzer Workspace
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
