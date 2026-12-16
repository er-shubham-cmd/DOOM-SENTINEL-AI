import React, { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { Badge, Button, Card } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import type { SecurityScanResponse } from "@/types";
import { severityColor, sourceLabel } from "@/utils/cn";

export function SecurityScannerPage() {
  const { workspace } = useAuth();
  const [result, setResult] = useState<SecurityScanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runScan = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.securityScan({
        code: workspace.code,
        language: workspace.language,
        filename: workspace.filename,
      });
      setResult(res);
    } catch (err: any) {
      setError(err?.message || "Security scan failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Defensive Security Vulnerability Scanner</h1>
          <p className="text-xs text-slate-400">
            Static defensive analysis for hardcoded secrets, SQL injection, insecure deserialization,
            weak cryptography, and unsafe sinks. Uploaded code is never executed.
          </p>
        </div>
        <Button onClick={runScan} disabled={loading}>
          <ShieldAlert className="h-4 w-4" /> {loading ? "Scanning..." : "Run Security Scan"}
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <Card className="flex flex-wrap items-center justify-between gap-4 p-4">
            <div className="flex items-center gap-3">
              <Badge className={severityColor(result.risk_level)}>
                Overall Risk: {result.risk_level}
              </Badge>
              <span className="text-xs text-slate-300">
                {result.total_findings} finding(s) in <span className="font-mono">{result.filename}</span>
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {result.tools_used.map((tool) => (
                <Badge key={tool}>{tool}</Badge>
              ))}
            </div>
          </Card>

          {result.findings.length === 0 ? (
            <Card className="flex items-center gap-3 p-6 text-sm text-emerald-300">
              <ShieldCheck className="h-5 w-5" />
              No security vulnerabilities matched defensive static rules in this file.
            </Card>
          ) : (
            <div className="space-y-3">
              {result.findings.map((f, idx) => (
                <Card key={idx} className="p-5 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className={severityColor(f.severity)}>{f.severity}</Badge>
                      <Badge>{f.category}</Badge>
                      {f.cwe_id && <Badge className="text-accentCyan">{f.cwe_id}</Badge>}
                    </div>
                    <span className="font-mono text-xs text-slate-400">Line {f.line_number}</span>
                  </div>
                  <h3 className="text-sm font-semibold text-slate-100">{f.title}</h3>
                  <p className="text-xs text-slate-300">{f.description}</p>
                  <p className="text-xs text-amber-300/90">
                    <strong>Potential Impact:</strong> {f.potential_impact}
                  </p>
                  <p className="text-xs text-emerald-300/90">
                    <strong>Recommended Secure Practice:</strong> {f.recommended_practice}
                  </p>
                  {f.code_snippet && (
                    <pre className="overflow-x-auto rounded-lg border border-border bg-canvas p-3 font-mono text-xs text-slate-300">
                      {f.code_snippet}
                    </pre>
                  )}
                  <p className="text-[11px] text-slate-400">
                    Detection Source: {sourceLabel(f.detection_source)} • Confidence:{" "}
                    {Math.round(f.confidence * 100)}%
                  </p>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
