import React, { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Filter, Play, Wand2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { CodeEditorPane } from "@/components/CodeEditorPane";
import { Badge, Button, Card, ErrorBanner, Select } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import { severityColor, sourceLabel } from "@/utils/cn";

export function BugDetectionPage() {
  const { workspace, setWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const [severityFilter, setSeverityFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const analysis = workspace.activeAnalysis;
  const issues = analysis?.issues || [];

  const categories = useMemo(
    () => Array.from(new Set(issues.map((i) => i.category))),
    [issues]
  );

  const filteredIssues = useMemo(
    () =>
      issues.filter((i) => {
        if (severityFilter !== "ALL" && i.severity !== severityFilter) return false;
        if (categoryFilter !== "ALL" && i.category !== categoryFilter) return false;
        return true;
      }),
    [issues, severityFilter, categoryFilter]
  );

  const runBugScan = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.analyzeCode({
        code: workspace.code,
        language: workspace.language,
        filename: workspace.filename,
        analysis_type: "bugs",
        include_ai: true,
      });
      setWorkspace((prev) => ({
        ...prev,
        activeAnalysis: res,
        selectedLine: res.issues[0]?.line_number ?? null,
      }));
      await queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
    } catch (err: any) {
      setError(err?.message || "Bug detection failed");
    } finally {
      setRunning(false);
    }
  };

  const toggleResolve = async (issueId: number, current: boolean) => {
    setError(null);
    try {
      const updated = await api.resolveIssue(issueId, !current);
      if (!analysis) return;
      setWorkspace((prev) => ({
        ...prev,
        activeAnalysis: prev.activeAnalysis
          ? {
              ...prev.activeAnalysis,
              issues: prev.activeAnalysis.issues.map((item) =>
                item.id === issueId ? updated : item
              ),
            }
          : null,
      }));
      await queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
    } catch (err: any) {
      setError(err?.message || "Failed to update issue status");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Intelligent Bug Detection</h1>
          <p className="text-xs text-slate-400">
            Click any issue to highlight and jump directly to the affected line in Monaco Editor.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button onClick={runBugScan} disabled={running}>
            <Play className="h-4 w-4" /> {running ? "Scanning..." : "Run Bug Detection"}
          </Button>
          <Button variant="secondary" onClick={() => navigate("/dashboard/fixer")}>
            <Wand2 className="h-4 w-4" /> Open AI Fixer
          </Button>
        </div>
      </div>

      <ErrorBanner message={error} />

      {/* Filters */}
      <Card className="flex flex-wrap items-center gap-3 p-4">
        <div className="flex items-center gap-2 text-xs text-slate-300">
          <Filter className="h-4 w-4 text-accentCyan" /> Filter Findings:
        </div>
        <Select value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
          <option value="ALL">All Severities ({issues.length})</option>
          <option value="Critical">Critical</option>
          <option value="High">High</option>
          <option value="Medium">Medium</option>
          <option value="Low">Low</option>
          <option value="Informational">Informational</option>
        </Select>

        <Select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
          <option value="ALL">All Categories</option>
          {categories.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </Select>
      </Card>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-6 space-y-3 max-h-[600px] overflow-y-auto pr-1">
          {filteredIssues.length === 0 ? (
            <Card className="p-6 text-center text-xs text-slate-400">
              No matching issues found. Run Bug Detection or adjust filters.
            </Card>
          ) : (
            filteredIssues.map((issue) => (
              <Card
                key={issue.id}
                className={`p-4 cursor-pointer transition-colors ${
                  workspace.selectedLine === issue.line_number
                    ? "border-accentCyan"
                    : "hover:border-slate-600"
                }`}
              >
                <div
                  onClick={() =>
                    setWorkspace((prev) => ({ ...prev, selectedLine: issue.line_number }))
                  }
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className={severityColor(issue.severity)}>{issue.severity}</Badge>
                      <Badge>{issue.category}</Badge>
                    </div>
                    <span className="font-mono text-xs text-accentCyan">
                      {issue.file_path} • Line {issue.line_number}
                    </span>
                  </div>

                  <h3 className="mt-2.5 text-sm font-semibold text-slate-100">{issue.title}</h3>
                  <p className="mt-1 text-xs text-slate-300">{issue.description}</p>
                  {issue.why_it_matters && (
                    <p className="mt-2 text-xs text-slate-400">
                      <span className="font-medium text-slate-200">Why it matters:</span>{" "}
                      {issue.why_it_matters}
                    </p>
                  )}
                  {issue.suggested_fix && (
                    <p className="mt-1.5 text-xs text-emerald-300/90">
                      <span className="font-medium">Recommended Fix:</span> {issue.suggested_fix}
                    </p>
                  )}

                  {issue.code_snippet && (
                    <pre className="mt-2.5 overflow-x-auto rounded-lg border border-border bg-canvas p-2.5 font-mono text-[11px] text-slate-300">
                      {issue.code_snippet}
                    </pre>
                  )}
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2.5 text-[11px] text-slate-400">
                  <span>
                    Source: <strong className="text-slate-200">{sourceLabel(issue.detection_source)}</strong>{" "}
                    • Confidence: {Math.round(issue.confidence * 100)}%
                  </span>
                  <Button
                    size="sm"
                    variant={issue.is_resolved ? "outline" : "secondary"}
                    onClick={() => void toggleResolve(issue.id, issue.is_resolved)}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                    {issue.is_resolved ? "Resolved" : "Mark Resolved"}
                  </Button>
                </div>
              </Card>
            ))
          )}
        </div>

        <div className="lg:col-span-6">
          <CodeEditorPane
            code={workspace.code}
            language={workspace.language}
            filename={workspace.filename}
            highlightLine={workspace.selectedLine}
            height="580px"
            onChange={(val) => setWorkspace((prev) => ({ ...prev, code: val }))}
          />
        </div>
      </div>
    </div>
  );
}
