import React, { useState } from "react";
import { Languages, MessageSquareCode, Sparkles, Wand2 } from "lucide-react";
import { DiffComparisonPane } from "@/components/DiffComparisonPane";
import { Badge, Button, Card, CardHeader, ErrorBanner, Input, Select } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import type { ExplainResponse, FixResponse } from "@/types";

const EXPLAIN_QUESTIONS = [
  "What does this code do?",
  "Explain this function.",
  "Why is this error happening?",
  "What is the logic behind this code?",
  "What are the possible edge cases?",
  "Is this code efficient?",
  "How can I improve this code?",
];

export function CodeFixerPage() {
  const { workspace, setWorkspace } = useAuth();
  const [question, setQuestion] = useState(EXPLAIN_QUESTIONS[0]);
  const [selectedBlock, setSelectedBlock] = useState("");
  const [includeBengali, setIncludeBengali] = useState(true);
  const [explainRes, setExplainRes] = useState<ExplainResponse | null>(null);
  const [fixRes, setFixRes] = useState<FixResponse | null>(null);
  const [originalBackup, setOriginalBackup] = useState<string | null>(null);
  const [loadingExplain, setLoadingExplain] = useState(false);
  const [loadingFix, setLoadingFix] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleExplain = async () => {
    setLoadingExplain(true);
    setStatusMessage(null);
    setError(null);
    try {
      const res = await api.explainCode({
        code: workspace.code,
        language: workspace.language,
        question,
        selected_block: selectedBlock || undefined,
        include_bengali: includeBengali,
      });
      setExplainRes(res);
    } catch (err: any) {
      setError(err?.message || "Failed to generate explanation");
    } finally {
      setLoadingExplain(false);
    }
  };

  const handleFix = async () => {
    setLoadingFix(true);
    setStatusMessage(null);
    setError(null);
    const firstIssue = workspace.activeAnalysis?.issues[0];
    try {
      const res = await api.fixCode({
        code: workspace.code,
        language: workspace.language,
        filename: workspace.filename,
        issue_title: firstIssue?.title,
        issue_description: firstIssue?.description,
        line_number: firstIssue?.line_number,
        analysis_id: workspace.activeAnalysis?.id,
      });
      setOriginalBackup(res.original_code);
      setFixRes(res);
      setWorkspace((prev) => ({ ...prev, suggestedCode: res.suggested_code }));
    } catch (err: any) {
      setError(err?.message || "Failed to generate fix");
    } finally {
      setLoadingFix(false);
    }
  };

  const handleAcceptFix = () => {
    if (!fixRes) return;
    setWorkspace((prev) => ({ ...prev, code: fixRes.suggested_code }));
    setStatusMessage("Suggested fix applied to workspace editor. Original version preserved for restore.");
  };

  const handleRejectFix = () => {
    setFixRes(null);
    setStatusMessage("Suggested fix rejected. Original code remains unchanged.");
  };

  const handleRestoreOriginal = () => {
    if (originalBackup !== null) {
      setWorkspace((prev) => ({ ...prev, code: originalBackup }));
      setStatusMessage("Restored original code version.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">AI Code Explanation & Validated Fixer</h1>
          <p className="text-xs text-slate-400">
            Generate multi-language explanations (English & optional Bengali) and side-by-side fixes
            re-validated with static checks.
          </p>
        </div>
        <Button onClick={handleFix} disabled={loadingFix}>
          <Wand2 className="h-4 w-4" /> {loadingFix ? "Generating & Validating Fix..." : "Generate Validated Fix"}
        </Button>
      </div>

      <ErrorBanner message={error} />

      {statusMessage && (
        <div className="rounded-xl border border-accentCyan/40 bg-accentCyan/10 px-4 py-2.5 text-xs text-accentCyan">
          {statusMessage}
        </div>
      )}

      {/* AI Code Explanation Module */}
      <Card>
        <CardHeader
          title="AI Code Explanation"
          subtitle="Ask targeted questions about the whole file or paste a specific function/block"
        />
        <div className="space-y-4 p-5">
          <div className="grid gap-3 md:grid-cols-3">
            <div className="md:col-span-2">
              <label className="mb-1 block text-xs text-slate-400">Question Prompt</label>
              <Select
                className="w-full"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
              >
                {EXPLAIN_QUESTIONS.map((q) => (
                  <option key={q} value={q}>
                    {q}
                  </option>
                ))}
              </Select>
            </div>
            <div className="flex items-end gap-2">
              <Button onClick={handleExplain} disabled={loadingExplain} className="w-full">
                <MessageSquareCode className="h-4 w-4" />{" "}
                {loadingExplain ? "Explaining..." : "Explain Code"}
              </Button>
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-400">
                Optional Selected Function / Code Block
              </label>
              <Input
                value={selectedBlock}
                onChange={(e) => setSelectedBlock(e.target.value)}
                placeholder="Leave blank to explain entire active editor file"
              />
            </div>
            <div className="flex items-end pb-2">
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={includeBengali}
                  onChange={(e) => setIncludeBengali(e.target.checked)}
                />
                <Languages className="h-4 w-4 text-accentCyan" />
                Include Bengali Explanation (বাংলা ব্যাখ্যা)
              </label>
            </div>
          </div>

          {explainRes && (
            <div className="grid gap-4 border-t border-border pt-4 lg:grid-cols-2">
              <div className="rounded-xl border border-border bg-canvas p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-accentCyan">Simple English</span>
                  <Badge>{explainRes.provider_used}</Badge>
                </div>
                <p className="text-xs leading-relaxed text-slate-200">{explainRes.simple_english}</p>
                {explainRes.bengali_explanation && (
                  <div className="mt-3 border-t border-border pt-3">
                    <p className="text-xs font-semibold text-violet-300">Bengali Explanation</p>
                    <p className="mt-1 text-xs leading-relaxed text-slate-200">
                      {explainRes.bengali_explanation}
                    </p>
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-border bg-canvas p-4 space-y-2">
                <span className="text-xs font-semibold text-accentBlue">
                  Detailed Technical Breakdown
                </span>
                <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-slate-300">
                  {explainRes.detailed_technical}
                </pre>
                {explainRes.edge_cases.length > 0 && (
                  <div className="pt-2">
                    <p className="text-[11px] font-semibold text-slate-200">Potential Edge Cases:</p>
                    <ul className="mt-1 list-disc pl-4 text-xs text-slate-400">
                      {explainRes.edge_cases.map((ec, i) => (
                        <li key={i}>{ec}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </Card>

      {/* AI Code Fixer Diff */}
      {fixRes && (
        <Card className="p-5">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-accentCyan" />
              <h2 className="text-sm font-semibold text-slate-100">Suggested Fix & Validation</h2>
            </div>
            <Badge>{fixRes.provider_used}</Badge>
          </div>
          <DiffComparisonPane
            originalCode={fixRes.original_code}
            suggestedCode={fixRes.suggested_code}
            language={fixRes.language}
            filename={workspace.filename}
            changedLines={fixRes.changed_lines}
            explanation={fixRes.explanation}
            expectedImprovement={fixRes.expected_improvement}
            validation={fixRes.validation}
            onAccept={handleAcceptFix}
            onReject={handleRejectFix}
            onRestoreOriginal={handleRestoreOriginal}
          />
        </Card>
      )}
    </div>
  );
}
