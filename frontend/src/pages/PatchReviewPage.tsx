import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  CheckCircle2,
  AlertTriangle,
  Code2,
  FileText,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  GitCompare,
  RotateCcw,
  X,
} from "lucide-react";
import { Badge, Button, Card, ErrorBanner } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import { DiffComparisonPane } from "@/components/DiffComparisonPane";
import { severityColor, sourceLabel } from "@/utils/cn";

export function PatchReviewPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { analysisId } = useParams<{ analysisId: string }>();
  const [patches, setPatches] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedPatch, setSelectedPatch] = useState<any | null>(null);
  const [verifying, setVerifying] = useState(false);

  useEffect(() => {
    if (analysisId) {
      fetchPatches();
    }
  }, [analysisId]);

  const fetchPatches = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listPatches(analysisId ? parseInt(analysisId) : undefined);
      setPatches(res);
    } catch (err: any) {
      setError(err?.message || "Failed to load patches");
    } finally {
      setLoading(false);
    }
  };

  const handlePatchClick = async (patch: any) => {
    try {
      const detail = await api.getPatch(patch.patch_id);
      setSelectedPatch(detail);
    } catch (err: any) {
      setError(err?.message || "Failed to load patch details");
    }
  };

  const handleApprove = async (patchId: number, approve: boolean) => {
    setError(null);
    try {
      await api.approvePatch(patchId, approve);
      const updated = patches.map((p) =>
        p.patch_id === patchId ? { ...p, is_approved: approve, status: approve ? "approved" : "rejected" } : p
      );
      setPatches(updated);
      if (selectedPatch?.patch_id === patchId) {
        setSelectedPatch({ ...selectedPatch, is_approved: approve, status: approve ? "approved" : "rejected" });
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
      await fetchPatches();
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

  const handleBack = () => {
    navigate(-1);
  };

  if (loading) {
    return <div className="text-sm text-slate-400">Loading patches...</div>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={handleBack}>
            <ChevronLeft className="h-4 w-4" /> Back
          </Button>
          <div>
            <h1 className="text-xl font-bold text-slate-50">Patch Review</h1>
            <p className="text-xs text-slate-400">
              Review and approve AI-generated patches before applying them to your codebase.
            </p>
          </div>
        </div>
        {selectedPatch && (
          <div className="flex items-center gap-2">
            <Button
              variant={selectedPatch.is_approved ? "outline" : "secondary"}
              size="sm"
              onClick={() => handleApprove(selectedPatch.patch_id, !selectedPatch.is_approved)}
            >
              {selectedPatch.is_approved ? "Approved" : "Approve"}
            </Button>
            <Button
              size="sm"
              onClick={() => handleVerify(selectedPatch.patch_id)}
              disabled={verifying}
            >
              {verifying ? "Verifying..." : "Run Verification"}
            </Button>
          </div>
        )}
      </div>

      <ErrorBanner message={error} />

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Patch List */}
        <div className="lg:col-span-4 space-y-3 max-h-[700px] overflow-y-auto pr-1">
          {patches.length === 0 ? (
            <Card className="p-6 text-center text-xs text-slate-400">
              No patches generated for this analysis yet.
            </Card>
          ) : (
            patches.map((patch) => (
              <div
                key={patch.patch_id}
                className={`p-4 cursor-pointer transition-colors rounded-xl border border-border bg-surface/90 ${
                  selectedPatch?.patch_id === patch.patch_id
                    ? "border-accentCyan bg-accentCyan/5"
                    : "hover:border-slate-600"
                }`}
                onClick={() => handlePatchClick(patch)}
              >
                <Card className="p-0 border-none bg-transparent">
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
                </Card>
              </div>
            ))
          )}
        </div>

        {/* Patch Detail / Diff View */}
        <div className="lg:col-span-8">
          {selectedPatch ? (
            <DiffComparisonPane
              originalCode={selectedPatch.original_code}
              suggestedCode={selectedPatch.suggested_code}
              language={patches.find((p) => p.patch_id === selectedPatch.patch_id)?.language || "python"}
              filename={selectedPatch.file_path}
              changedLines={selectedPatch.changed_lines || []}
              explanation={selectedPatch.explanation}
              expectedImprovement={selectedPatch.expected_improvement}
              onAccept={() => handleApprove(selectedPatch.patch_id, true)}
              onReject={() => handleApprove(selectedPatch.patch_id, false)}
              onRestoreOriginal={() => setSelectedPatch({ ...selectedPatch, is_approved: false, status: "rejected" })}
            />
          ) : (
            <Card className="p-8 text-center">
              <FileText className="mx-auto mb-4 h-12 w-12 text-slate-500" />
              <p className="text-base font-semibold text-slate-100">Select a patch to review</p>
              <p className="mt-1 text-xs text-slate-400">
                Click any patch in the sidebar to view its diff and approve or reject it.
              </p>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

// Extend the API service with patch methods (will be moved to api.ts)
declare module "@/services/api" {
  interface ApiClient {
    listPatches: (analysisId?: number) => Promise<any[]>;
    getPatch: (patchId: number) => Promise<any>;
    approvePatch: (patchId: number, approve: boolean) => Promise<any>;
    verifyPatch: (patchId: number) => Promise<any>;
  }
}