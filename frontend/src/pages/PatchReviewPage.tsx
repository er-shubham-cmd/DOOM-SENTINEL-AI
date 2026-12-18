import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  CheckCircle2,
  ChevronLeft,
  FileText,
  GitBranch,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import { Badge, Button, Card, ErrorBanner } from "@/components/ui/Primitives";
import { api } from "@/services/api";
import { DiffComparisonPane } from "@/components/DiffComparisonPane";
import { severityColor } from "@/utils/cn";

function inferLanguageFromPath(filePath?: string): string {
  const lower = (filePath || "").toLowerCase();
  if (lower.endsWith(".ts") || lower.endsWith(".tsx")) return "typescript";
  if (lower.endsWith(".js") || lower.endsWith(".jsx")) return "javascript";
  if (lower.endsWith(".java")) return "java";
  if (lower.endsWith(".go")) return "go";
  if (lower.endsWith(".php")) return "php";
  if (lower.endsWith(".cpp") || lower.endsWith(".hpp")) return "cpp";
  if (lower.endsWith(".c") || lower.endsWith(".h")) return "c";
  return "python";
}

export function PatchReviewPage() {
  const navigate = useNavigate();
  const { analysisId } = useParams<{ analysisId: string }>();

  const [tab, setTab] = useState<"single" | "sets">("single");
  const [patches, setPatches] = useState<any[]>([]);
  const [patchSets, setPatchSets] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedPatch, setSelectedPatch] = useState<any | null>(null);
  const [selectedPatchSet, setSelectedPatchSet] = useState<any | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const parsedAnalysisId = analysisId ? parseInt(analysisId, 10) : undefined;

  const fetchAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [singleRes, setsRes] = await Promise.all([
        api.listPatches(parsedAnalysisId),
        api.listPatchSets(parsedAnalysisId),
      ]);
      setPatches(singleRes);
      setPatchSets(setsRes);
      if (singleRes.length === 0 && setsRes.length > 0) {
        setTab("sets");
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load patches");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAll();
  }, [analysisId]);

  const handlePatchClick = async (patch: any) => {
    try {
      const detail = await api.getPatch(patch.patch_id);
      setSelectedPatch(detail);
    } catch (err: any) {
      setError(err?.message || "Failed to load patch details");
    }
  };

  const handlePatchSetClick = async (ps: any) => {
    try {
      const detail = await api.getPatchSet(ps.patch_set_id);
      setSelectedPatchSet(detail);
    } catch (err: any) {
      setError(err?.message || "Failed to load coordinated patch set details");
    }
  };

  const handleApprove = async (patchId: number, approve: boolean) => {
    setError(null);
    try {
      await api.approvePatch(patchId, approve);
      await fetchAll();
      if (selectedPatch?.patch_id === patchId) {
        const detail = await api.getPatch(patchId);
        setSelectedPatch(detail);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to update patch approval");
    }
  };

  const handleVerify = async (patchId: number) => {
    setVerifying(true);
    setError(null);
    try {
      await api.verifyPatch(patchId);
      await fetchAll();
      if (selectedPatch?.patch_id === patchId) {
        const detail = await api.getPatch(patchId);
        setSelectedPatch(detail);
      }
    } catch (err: any) {
      setError(err?.message || "Patch verification failed");
    } finally {
      setVerifying(false);
    }
  };

  const handleApply = async (patchId: number) => {
    setError(null);
    try {
      await api.applyPatch(patchId);
      await fetchAll();
      if (selectedPatch?.patch_id === patchId) {
        const detail = await api.getPatch(patchId);
        setSelectedPatch(detail);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to apply patch");
    }
  };

  const handleRollback = async (patchId: number) => {
    setError(null);
    setStatusMessage(null);
    try {
      const rb = await api.rollbackPatch(patchId);
      await fetchAll();
      if (selectedPatch?.patch_id === patchId) {
        const detail = await api.getPatch(patchId);
        setSelectedPatch(detail);
      }
      setStatusMessage(
        `Patch #${patchId} rolled back (verified=${Boolean(rb.rollback_verified)}, hash=${rb.restored_hash || "preserved"}).`
      );
    } catch (err: any) {
      setError(err?.message || "Failed to roll back patch");
    }
  };

  const handleRegenerate = async (patchId: number) => {
    setError(null);
    setStatusMessage(null);
    setVerifying(true);
    try {
      const next = await api.regeneratePatch(patchId);
      await fetchAll();
      const detail = await api.getPatch(next.patch_id);
      setSelectedPatch(detail);
      setStatusMessage(`Generated new candidate Patch #${next.patch_id} (previous Patch #${patchId} rejected).`);
    } catch (err: any) {
      setError(err?.message || "Failed to regenerate patch");
    } finally {
      setVerifying(false);
    }
  };

  const handleGeneratePatchSet = async () => {
    if (!parsedAnalysisId) return;
    setError(null);
    setVerifying(true);
    try {
      const ps = await api.generatePatchSet({ analysis_id: parsedAnalysisId });
      await fetchAll();
      setTab("sets");
      setSelectedPatchSet(ps);
    } catch (err: any) {
      setError(err?.message || "Failed to generate coordinated patch set");
    } finally {
      setVerifying(false);
    }
  };

  const handlePatchSetAction = async (
    action: "verify" | "approve" | "reject" | "apply" | "rollback",
    patchSetId: number
  ) => {
    setError(null);
    setVerifying(true);
    try {
      let updated;
      if (action === "verify") updated = await api.verifyPatchSet(patchSetId);
      else if (action === "approve") updated = await api.approvePatchSet(patchSetId, true);
      else if (action === "reject") updated = await api.approvePatchSet(patchSetId, false);
      else if (action === "apply") updated = await api.applyPatchSet(patchSetId);
      else updated = await api.rollbackPatchSet(patchSetId);
      await fetchAll();
      if (updated?.files) {
        setSelectedPatchSet(updated);
      } else {
        const detail = await api.getPatchSet(patchSetId);
        setSelectedPatchSet(detail);
      }
      if (action === "rollback") {
        setStatusMessage(
          `PatchSet #${patchSetId} rolled back (verified=${Boolean(updated?.rollback_verified ?? true)}).`
        );
      }
    } catch (err: any) {
      setError(err?.message || `Patch set ${action} failed`);
    } finally {
      setVerifying(false);
    }
  };

  if (loading) {
    return <div className="text-sm text-slate-400">Loading patches...</div>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => navigate(-1)}>
            <ChevronLeft className="h-4 w-4" /> Back
          </Button>
          <div>
            <h1 className="text-xl font-bold text-slate-50">Patch Review & Approval</h1>
            <p className="text-xs text-slate-400">
              Inspect diffs, verify in the sandbox, approve before applying, or roll back single-file and multi-file patch sets.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant={tab === "single" ? "primary" : "outline"}
            size="sm"
            onClick={() => setTab("single")}
          >
            Single-File Patches ({patches.length})
          </Button>
          <Button
            variant={tab === "sets" ? "primary" : "outline"}
            size="sm"
            onClick={() => setTab("sets")}
          >
            <GitBranch className="h-3.5 w-3.5" /> Multi-File Patch Sets ({patchSets.length})
          </Button>
          {parsedAnalysisId && (
            <Button variant="secondary" size="sm" onClick={handleGeneratePatchSet} disabled={verifying}>
              Generate Coordinated Patch Set
            </Button>
          )}
        </div>
      </div>

      <ErrorBanner message={error} />

      {statusMessage && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300">
          {statusMessage}
        </div>
      )}

      {tab === "single" ? (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-3 max-h-[700px] overflow-y-auto pr-1">
            {patches.length === 0 ? (
              <Card className="p-6 text-center text-xs text-slate-400">
                No single-file patches generated yet. Run the Autonomous Agent or AI Patch Generator first.
              </Card>
            ) : (
              patches.map((patch) => (
                <div
                  key={patch.patch_id}
                  className={`p-4 cursor-pointer transition-colors rounded-xl border bg-surface/90 ${
                    selectedPatch?.patch_id === patch.patch_id
                      ? "border-accentCyan bg-accentCyan/5"
                      : "border-border hover:border-slate-600"
                  }`}
                  onClick={() => handlePatchClick(patch)}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge className={severityColor(patch.status === "approved" ? "High" : "Medium")}>
                      {patch.status}
                    </Badge>
                    {patch.is_approved && (
                      <Badge className="border-emerald-500/30 bg-emerald-500/15 text-emerald-400">
                        Approved
                      </Badge>
                    )}
                    {patch.is_applied && (
                      <Badge className="border-accentCyan/30 bg-accentCyan/15 text-accentCyan">
                        Applied
                      </Badge>
                    )}
                  </div>
                  <p className="mt-2 text-sm font-semibold text-slate-100 truncate">{patch.title}</p>
                  <p className="mt-1 text-xs text-slate-400 font-mono">{patch.file_path}</p>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                    <span>AI: {patch.is_ai_generated ? "Yes" : "No"}</span>
                    <span>Provider: {patch.provider_used}</span>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="lg:col-span-8 space-y-3">
            {selectedPatch && (
              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button
                  variant={selectedPatch.is_approved ? "outline" : "secondary"}
                  size="sm"
                  onClick={() => handleApprove(selectedPatch.patch_id, !selectedPatch.is_approved)}
                >
                  {selectedPatch.is_approved ? "Revoke Approval" : "Approve"}
                </Button>
                <Button
                  size="sm"
                  onClick={() => handleVerify(selectedPatch.patch_id)}
                  disabled={verifying}
                >
                  {verifying ? "Verifying..." : "Run Verification"}
                </Button>
                {selectedPatch.is_approved && !selectedPatch.is_applied && (
                  <Button variant="secondary" size="sm" onClick={() => handleApply(selectedPatch.patch_id)}>
                    Apply Patch
                  </Button>
                )}
                {(selectedPatch.is_applied || selectedPatch.status === "approved") && (
                  <Button variant="outline" size="sm" onClick={() => handleRollback(selectedPatch.patch_id)}>
                    <RotateCcw className="h-3.5 w-3.5" /> Rollback
                  </Button>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => handleRegenerate(selectedPatch.patch_id)}
                  disabled={verifying}
                >
                  Regenerate
                </Button>
              </div>
            )}

            {selectedPatch ? (
              <DiffComparisonPane
                originalCode={selectedPatch.original_code}
                suggestedCode={selectedPatch.suggested_code}
                language={inferLanguageFromPath(selectedPatch.file_path)}
                filename={selectedPatch.file_path}
                changedLines={selectedPatch.changed_lines || []}
                explanation={selectedPatch.explanation}
                expectedImprovement={selectedPatch.expected_improvement}
                onAccept={() => handleApprove(selectedPatch.patch_id, true)}
                onReject={() => handleApprove(selectedPatch.patch_id, false)}
                onRestoreOriginal={() => handleRollback(selectedPatch.patch_id)}
              />
            ) : (
              <Card className="p-8 text-center">
                <FileText className="mx-auto mb-4 h-12 w-12 text-slate-500" />
                <p className="text-base font-semibold text-slate-100">Select a patch to review</p>
                <p className="mt-1 text-xs text-slate-400">
                  Inspect diffs, verify against the sandbox, approve, apply, or roll back.
                </p>
              </Card>
            )}
          </div>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-3 max-h-[700px] overflow-y-auto pr-1">
            {patchSets.length === 0 ? (
              <Card className="p-6 text-center text-xs text-slate-400">
                No coordinated multi-file patch sets generated yet.
              </Card>
            ) : (
              patchSets.map((ps) => (
                <div
                  key={ps.patch_set_id}
                  className={`p-4 cursor-pointer transition-colors rounded-xl border bg-surface/90 ${
                    selectedPatchSet?.patch_set_id === ps.patch_set_id
                      ? "border-accentCyan bg-accentCyan/5"
                      : "border-border hover:border-slate-600"
                  }`}
                  onClick={() => handlePatchSetClick(ps)}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge className="border-accentBlue/30 bg-accentBlue/10 text-blue-300">
                      {ps.verification_status}
                    </Badge>
                    <Badge className="border-border bg-panel text-slate-300">{ps.status}</Badge>
                  </div>
                  <p className="mt-2 text-sm font-semibold text-slate-100">{ps.title}</p>
                  <p className="mt-1 text-xs text-slate-400">
                    {ps.affected_files?.length || 0} file(s): {(ps.affected_files || []).join(", ")}
                  </p>
                </div>
              ))
            )}
          </div>

          <div className="lg:col-span-8 space-y-4">
            {selectedPatchSet ? (
              <Card className="p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold text-slate-50">{selectedPatchSet.title}</h2>
                      <Badge className="border-accentCyan/30 bg-accentCyan/10 text-accentCyan">
                        {selectedPatchSet.verification_status}
                      </Badge>
                      {selectedPatchSet.regression_detected && (
                        <Badge className="border-red-500/30 bg-red-500/10 text-red-300">
                          Regression Detected
                        </Badge>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-slate-400">{selectedPatchSet.summary}</p>
                    <p className="mt-1 text-[11px] font-mono text-slate-400">
                      {selectedPatchSet.verification_summary}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      onClick={() => handlePatchSetAction("verify", selectedPatchSet.patch_set_id)}
                      disabled={verifying}
                    >
                      <ShieldCheck className="h-3.5 w-3.5" /> Verify Set
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        handlePatchSetAction(
                          selectedPatchSet.is_approved ? "reject" : "approve",
                          selectedPatchSet.patch_set_id
                        )
                      }
                      disabled={verifying}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {selectedPatchSet.is_approved ? "Reject" : "Approve"}
                    </Button>
                    {selectedPatchSet.is_approved && !selectedPatchSet.is_applied && (
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => handlePatchSetAction("apply", selectedPatchSet.patch_set_id)}
                        disabled={verifying}
                      >
                        Apply Set Atomically
                      </Button>
                    )}
                    {(selectedPatchSet.is_applied || selectedPatchSet.status === "approved") && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => handlePatchSetAction("rollback", selectedPatchSet.patch_set_id)}
                        disabled={verifying}
                      >
                        <RotateCcw className="h-3.5 w-3.5" /> Rollback Set
                      </Button>
                    )}
                  </div>
                </div>

                <div className="space-y-3">
                  {(selectedPatchSet.files || []).map((f: any) => (
                    <div key={f.id} className="rounded-lg border border-border bg-canvas/80 p-3 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-accentCyan">{f.file_path}</span>
                        <span className="text-[11px] text-slate-400">{f.change_reason}</span>
                      </div>
                      <pre className="max-h-56 overflow-auto rounded bg-slate-950/80 p-3 font-mono text-[11px] text-slate-200">
                        {f.file_diff || "No diff lines"}
                      </pre>
                    </div>
                  ))}
                </div>
              </Card>
            ) : (
              <Card className="p-8 text-center">
                <GitBranch className="mx-auto mb-4 h-12 w-12 text-slate-500" />
                <p className="text-base font-semibold text-slate-100">Select a coordinated patch set</p>
                <p className="mt-1 text-xs text-slate-400">
                  Review multi-file diffs, combined sandbox verification, approval, atomic apply, and rollback.
                </p>
              </Card>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
