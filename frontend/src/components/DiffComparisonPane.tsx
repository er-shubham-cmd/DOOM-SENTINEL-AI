import React from "react";
import { DiffEditor } from "@monaco-editor/react";
import { CheckCircle2, AlertTriangle, Copy, Download, RotateCcw } from "lucide-react";
import { Badge, Button } from "@/components/ui/Primitives";
import type { FixValidationResult } from "@/types";
import { LANGUAGE_META, SupportedLanguage } from "@/utils/examples";

interface DiffComparisonPaneProps {
  originalCode: string;
  suggestedCode: string;
  language: string;
  filename: string;
  changedLines?: number[];
  explanation?: string;
  expectedImprovement?: string;
  validation?: FixValidationResult | null;
  onAccept?: () => void;
  onReject?: () => void;
  onRestoreOriginal?: () => void;
}

export function DiffComparisonPane({
  originalCode,
  suggestedCode,
  language,
  filename,
  changedLines = [],
  explanation,
  expectedImprovement,
  validation,
  onAccept,
  onReject,
  onRestoreOriginal,
}: DiffComparisonPaneProps) {
  const monacoLanguage =
    LANGUAGE_META[language as SupportedLanguage]?.monacoId || "python";

  const copyImproved = async () => {
    await navigator.clipboard.writeText(suggestedCode);
  };

  const downloadImproved = () => {
    const blob = new Blob([suggestedCode], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `fixed_${filename}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      {validation && (
        <div
          className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border p-4 ${
            validation.passed
              ? "border-emerald-500/30 bg-emerald-500/10"
              : "border-amber-500/30 bg-amber-500/10"
          }`}
        >
          <div className="flex items-start gap-3">
            {validation.passed ? (
              <CheckCircle2 className="mt-0.5 h-5 w-5 text-emerald-400" />
            ) : (
              <AlertTriangle className="mt-0.5 h-5 w-5 text-amber-400" />
            )}
            <div>
              <p className="text-sm font-semibold text-slate-100">
                {validation.passed ? "Post-Fix Static Validation Passed" : "Needs Developer Review"}
              </p>
              <p className="mt-0.5 text-xs text-slate-300">{validation.summary}</p>
              <div className="mt-2 flex flex-wrap gap-2 text-xs text-slate-300">
                <Badge>Previous issues: {validation.previous_issue_count}</Badge>
                <Badge>New issues: {validation.new_issue_count}</Badge>
                <Badge>Syntax valid: {validation.syntax_valid ? "Yes" : "No"}</Badge>
                <Badge>Changed lines: {changedLines.length}</Badge>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {onAccept && (
              <Button size="sm" onClick={onAccept}>
                Accept Suggestion
              </Button>
            )}
            {onReject && (
              <Button size="sm" variant="outline" onClick={onReject}>
                Reject
              </Button>
            )}
            {onRestoreOriginal && (
              <Button size="sm" variant="ghost" onClick={onRestoreOriginal}>
                <RotateCcw className="h-3.5 w-3.5" /> Restore Original
              </Button>
            )}
          </div>
        </div>
      )}

      {(explanation || expectedImprovement) && (
        <div className="rounded-xl border border-border bg-panel/60 p-4 text-xs text-slate-300 space-y-1.5">
          {explanation && (
            <p>
              <span className="font-semibold text-slate-100">Change Explanation:</span> {explanation}
            </p>
          )}
          {expectedImprovement && (
            <p>
              <span className="font-semibold text-accentCyan">Expected Improvement:</span>{" "}
              {expectedImprovement}
            </p>
          )}
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-border bg-canvas">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-panel/70 px-4 py-2 text-xs">
          <div className="flex items-center gap-4">
            <span className="font-medium text-slate-300">Left: Original Code</span>
            <span className="font-medium text-accentCyan">Right: Suggested Code</span>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" onClick={copyImproved}>
              <Copy className="h-3.5 w-3.5" /> Copy Improved
            </Button>
            <Button size="sm" variant="ghost" onClick={downloadImproved}>
              <Download className="h-3.5 w-3.5" /> Download Improved
            </Button>
          </div>
        </div>

        <DiffEditor
          height="460px"
          language={monacoLanguage}
          original={originalCode}
          modified={suggestedCode}
          theme="vs-dark"
          options={{
            readOnly: true,
            renderSideBySide: true,
            fontSize: 13,
            fontFamily: "'JetBrains Mono', monospace",
            automaticLayout: true,
            minimap: { enabled: false },
          }}
        />
      </div>
    </div>
  );
}
