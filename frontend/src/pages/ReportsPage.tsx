import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileDown, FileJson, FileText } from "lucide-react";
import { Badge, Button, Card, CardHeader, ErrorBanner } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import { severityColor } from "@/utils/cn";

export function ReportsPage() {
  const { workspace } = useAuth();
  const analysisId = workspace.activeAnalysis?.id;
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const { data: report, isLoading, error } = useQuery({
    queryKey: ["report", analysisId],
    queryFn: () => api.getReport(analysisId!),
    enabled: Boolean(analysisId),
  });

  const handleDownload = async (format: "pdf" | "json") => {
    if (!analysisId) return;
    setDownloadError(null);
    try {
      await api.downloadReport(analysisId, format);
    } catch (err: any) {
      setDownloadError(err?.message || `Failed to download ${format.toUpperCase()} report`);
    }
  };

  if (!analysisId) {
    return (
      <Card className="p-8 text-center text-xs text-slate-400">
        <FileText className="mx-auto mb-3 h-8 w-8 text-slate-600" />
        Run an analysis or open one from Analysis History to preview and download PDF/JSON reports.
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Analysis Report #{analysisId}</h1>
          <p className="text-xs text-slate-400">
            Professional report generated directly from persisted analysis findings.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => void handleDownload("json")}>
            <FileJson className="h-4 w-4" /> Download JSON
          </Button>
          <Button onClick={() => void handleDownload("pdf")}>
            <FileDown className="h-4 w-4" /> Download PDF
          </Button>
        </div>
      </div>

      <ErrorBanner message={downloadError || (error as Error)?.message || null} />

      {isLoading || !report ? (
        <div className="text-xs text-slate-400">Generating report preview...</div>
      ) : (
        <div className="space-y-5">
          <Card className="p-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div>
              <p className="text-slate-400">Project / File</p>
              <p className="mt-1 font-semibold text-slate-100">{report.project_name}</p>
              <p className="font-mono text-accentCyan">{report.filename}</p>
            </div>
            <div>
              <p className="text-slate-400">Scope</p>
              <p className="mt-1 font-semibold text-slate-100">
                {report.files_analyzed} file(s) • {report.total_lines_analyzed} lines
              </p>
              <p className="uppercase text-slate-300">{report.language}</p>
            </div>
            <div>
              <p className="text-slate-400">Scores</p>
              <p className="mt-1 font-semibold text-slate-100">Quality: {report.quality_score}/100</p>
              <p className="text-slate-300">ML Risk: {report.ml_risk_score ?? 0}%</p>
            </div>
            <div>
              <p className="text-slate-400">Issues</p>
              <p className="mt-1 font-semibold text-slate-100">
                {report.total_detected_issues} total findings
              </p>
            </div>
          </Card>

          <Card>
            <CardHeader title="Validation Summary" />
            <div className="p-5 text-xs text-slate-300 space-y-2">
              <p>{report.validation_summary}</p>
              {report.ai_explanations?.map((note: string, idx: number) => (
                <p key={idx} className="text-slate-400">
                  • {note}
                </p>
              ))}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Findings Included in Report"
              subtitle="Bugs, Security Vulnerabilities, and Performance Issues"
            />
            <div className="divide-y divide-border">
              {[
                ...(report.bug_findings || []),
                ...(report.security_findings || []),
                ...(report.performance_findings || []),
              ].map((item: any) => (
                <div key={item.id} className="p-4 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge className={severityColor(item.severity)}>{item.severity}</Badge>
                      <Badge>{item.category}</Badge>
                      <span className="font-semibold text-slate-100">{item.title}</span>
                    </div>
                    <span className="font-mono text-slate-400">
                      {item.file_path}:L{item.line_number}
                    </span>
                  </div>
                  <p className="text-slate-300">{item.description}</p>
                  {item.suggested_fix && (
                    <p className="text-emerald-300">Fix: {item.suggested_fix}</p>
                  )}
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
