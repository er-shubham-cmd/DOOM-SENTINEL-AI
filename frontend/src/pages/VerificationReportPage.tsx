import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  AlertTriangle,
  FileText,
  ChevronLeft,
  Activity,
  GitCompare,
} from "lucide-react";
import { Badge, Button, Card, ErrorBanner, StatCard } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

interface Verification {
  verification_id: number;
  patch_id: number;
  status: string;
  syntax_valid: boolean;
  previous_issue_count: number;
  new_issue_count: number;
  resolved_issues: number;
  remaining_issues: number;
  regression_detected: boolean;
  summary: string;
  created_at: string;
}

export function VerificationReportPage() {
  const { user } = useAuth();
  const [verifications, setVerifications] = useState<Verification[]>([]);
  const [patchSets, setPatchSets] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchVerifications();
  }, []);

  const fetchVerifications = async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, setsRes] = await Promise.all([
        api.listVerifications(),
        api.listPatchSets().catch(() => []),
      ]);
      setVerifications(res);
      setPatchSets(setsRes);
    } catch (err: any) {
      setError(err?.message || "Failed to load verifications");
    } finally {
      setLoading(false);
    }
  };

  const getStatusColor = (status: string) => {
    switch (status) {
      case "VERIFIED":
        return "border-emerald-500/30 bg-emerald-500/10 text-emerald-300";
      case "FAILED":
        return "border-red-500/30 bg-red-500/10 text-red-300";
      case "PARTIALLY VERIFIED":
        return "border-amber-500/30 bg-amber-500/10 text-amber-300";
      default:
        return "border-slate-500/30 bg-slate-500/10 text-slate-300";
    }
  };

  const verifiedCount = verifications.filter((v) => v.status === "VERIFIED").length;
  const failedCount = verifications.filter((v) => v.status === "FAILED").length;
  const partialCount = verifications.filter((v) => v.status === "PARTIALLY VERIFIED").length;

  if (loading) {
    return <div className="text-sm text-slate-400">Loading verification report...</div>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Verification Report</h1>
          <p className="text-xs text-slate-400">
            Explicit patch verification statuses: VERIFIED / FAILED / PARTIALLY VERIFIED / NOT VERIFIED.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={fetchVerifications}>
          Refresh
        </Button>
      </div>

      <ErrorBanner message={error} />

      {/* Stats */}
      <div className="grid gap-4 sm:grid-cols-4">
        <StatCard
          label="Total Verifications"
          value={verifications.length}
          icon={<FileText className="h-5 w-5" />}
          accentClass="text-accentBlue"
        />
        <StatCard
          label="Verified"
          value={verifiedCount}
          icon={<CheckCircle2 className="h-5 w-5" />}
          accentClass="text-emerald-400"
        />
        <StatCard
          label="Failed"
          value={failedCount}
          icon={<AlertTriangle className="h-5 w-5" />}
          accentClass="text-red-400"
        />
        <StatCard
          label="Partially Verified"
          value={partialCount}
          icon={<GitCompare className="h-5 w-5" />}
          accentClass="text-amber-400"
        />
      </div>

      {/* Verifications List */}
      <div className="space-y-3">
        {verifications.length === 0 ? (
          <Card className="p-6 text-center text-xs text-slate-400">
            No verifications recorded yet. Run verification on patches to see results here.
          </Card>
        ) : (
          verifications.map((v) => (
            <Card key={v.verification_id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  {v.status === "VERIFIED" ? (
                    <CheckCircle2 className="h-6 w-6 text-emerald-400 shrink-0" />
                  ) : v.status === "FAILED" ? (
                    <AlertTriangle className="h-6 w-6 text-red-400 shrink-0" />
                  ) : (
                    <Activity className="h-6 w-6 text-amber-400 shrink-0" />
                  )}
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className={getStatusColor(v.status)}>{v.status}</Badge>
                      <span className="font-mono text-xs text-slate-400">
                        Patch #{v.patch_id}
                      </span>
                    </div>
                    <p className="mt-2 text-xs text-slate-300">{v.summary}</p>
                    <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                      <div className="rounded-lg border border-border bg-canvas/70 px-3 py-2">
                        <p className="text-slate-400">Previous Issues</p>
                        <p className="text-sm font-semibold text-slate-100">{v.previous_issue_count}</p>
                      </div>
                      <div className="rounded-lg border border-border bg-canvas/70 px-3 py-2">
                        <p className="text-slate-400">New Issues</p>
                        <p className="text-sm font-semibold text-slate-100">{v.new_issue_count}</p>
                      </div>
                      <div className="rounded-lg border border-border bg-canvas/70 px-3 py-2">
                        <p className="text-slate-400">Resolved</p>
                        <p className="text-sm font-semibold text-emerald-400">{v.resolved_issues}</p>
                      </div>
                      <div className="rounded-lg border border-border bg-canvas/70 px-3 py-2">
                        <p className="text-slate-400">Remaining</p>
                        <p className="text-sm font-semibold text-slate-100">{v.remaining_issues}</p>
                      </div>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                      <span>
                        Syntax Valid:{" "}
                        <span className={v.syntax_valid ? "text-emerald-400" : "text-red-400"}>
                          {v.syntax_valid ? "Yes" : "No"}
                        </span>
                      </span>
                      <span>
                        Regression:{" "}
                        <span className={v.regression_detected ? "text-red-400" : "text-emerald-400"}>
                          {v.regression_detected ? "Detected" : "None"}
                        </span>
                      </span>
                      <span>Created: {new Date(v.created_at).toLocaleString()}</span>
                    </div>
                  </div>
                </div>
              </div>
            </Card>
          ))
        )}
      </div>

      {/* Multi-File Coordinated PatchSet Verifications */}
      {patchSets.length > 0 && (
        <div className="space-y-3 pt-2">
          <h2 className="text-sm font-semibold text-slate-100">
            Coordinated Multi-File Patch Set Verifications
          </h2>
          {patchSets.map((ps) => (
            <Card key={ps.patch_set_id} className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge className={getStatusColor(ps.verification_status)}>{ps.verification_status}</Badge>
                  <span className="font-mono text-xs text-slate-300">{ps.title}</span>
                </div>
                <Badge className="border-border bg-panel text-slate-300">{ps.status}</Badge>
              </div>
              <p className="mt-2 text-xs text-slate-400">
                Files ({ps.affected_files?.length || 0}): {(ps.affected_files || []).join(", ")}
              </p>
              <p className="mt-1 text-xs font-mono text-slate-300">{ps.verification_summary}</p>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
