import React, { useState } from "react";
import { GitCompare, Sparkles } from "lucide-react";
import { DiffComparisonPane } from "@/components/DiffComparisonPane";
import { Button, Card, ErrorBanner } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import type { FixResponse } from "@/types";

export function ComparisonPage() {
  const { workspace, setWorkspace } = useAuth();
  const [fixRes, setFixRes] = useState<FixResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const storedVersion = workspace.activeAnalysis?.code_versions[0];
  const original = fixRes?.original_code || storedVersion?.original_code_stored || workspace.code;
  const suggested =
    fixRes?.suggested_code || storedVersion?.suggested_code || workspace.suggestedCode || workspace.code;

  const generateComparison = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.fixCode({
        code: workspace.code,
        language: workspace.language,
        filename: workspace.filename,
        analysis_id: workspace.activeAnalysis?.id,
      });
      setFixRes(res);
      setWorkspace((prev) => ({ ...prev, suggestedCode: res.suggested_code }));
    } catch (err: any) {
      setError(err?.message || "Failed to generate comparison");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Side-by-Side Code Comparison</h1>
          <p className="text-xs text-slate-400">
            Compare Original Code (left) against AI Suggested Code (right) with diff metrics and
            static validation checks.
          </p>
        </div>
        <Button onClick={generateComparison} disabled={loading}>
          <Sparkles className="h-4 w-4" />{" "}
          {loading ? "Preparing Diff..." : "Generate & Compare Fix"}
        </Button>
      </div>

      <ErrorBanner message={error} />

      {!fixRes && !storedVersion?.suggested_code && !workspace.suggestedCode ? (
        <Card className="p-8 text-center text-xs text-slate-400">
          <GitCompare className="mx-auto mb-3 h-8 w-8 text-slate-600" />
          Click <strong className="text-slate-200">Generate & Compare Fix</strong> to inspect added,
          removed, and modified lines alongside validation checks.
        </Card>
      ) : (
        <DiffComparisonPane
          originalCode={original}
          suggestedCode={suggested}
          language={workspace.language}
          filename={workspace.filename}
          changedLines={fixRes?.changed_lines}
          explanation={fixRes?.explanation}
          expectedImprovement={fixRes?.expected_improvement}
          validation={fixRes?.validation}
          onAccept={() => setWorkspace((prev) => ({ ...prev, code: suggested }))}
          onRestoreOriginal={() => setWorkspace((prev) => ({ ...prev, code: original }))}
        />
      )}
    </div>
  );
}
