import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  ChevronRight,
  Clock,
  Play,
  Search,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  X,
} from "lucide-react";
import { Badge, Button, Card, Input, Select } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

interface AgentStepDetail {
  step: string;
  status: string;
  message: string;
  detail?: {
    dependency_graph?: Record<string, string[]>;
    frameworks?: string[];
    root_cause_reports?: any[];
    reproduction?: {
      reproduced: boolean;
      reproduction_status?: string;
      command: string;
      exit_code: number;
      isolation_mode?: string;
      stdout?: string;
      stderr?: string;
      unsupported_reason?: string | null;
      summary: string;
    };
    analysis_id?: number;
    patch_set_id?: number | null;
    patch_set_status?: string | null;
  };
}

interface AgentExecution {
  id: number;
  analysis_id: number | null;
  project_name: string;
  status: string;
  current_step: string;
  progress_percent: number;
  step_details: string | null;
  total_issues_detected: number;
  patches_generated: number;
  patches_verified: number;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export function AgentHistoryPage() {
  const { workspace } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [executions, setExecutions] = useState<AgentExecution[]>([]);
  const [historyRepos, setHistoryRepos] = useState<any[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string>("");
  const [sandboxStatus, setSandboxStatus] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [selectedExecution, setSelectedExecution] = useState<AgentExecution | null>(null);

  const loadInitialData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [execRes, histRes, sbRes] = await Promise.all([
        api.listAgentExecutions(),
        api.listHistory().catch(() => ({ total: 0, items: [] })),
        api.getSandboxStatus().catch(() => null),
      ]);
      const safeExecs = Array.isArray(execRes) ? execRes : [];
      const repos = Array.isArray(histRes?.items) ? histRes.items : [];
      setExecutions(safeExecs);
      setHistoryRepos(repos);
      setSandboxStatus(sbRes);

      if (!selectedRepoId) {
        if (workspace.activeAnalysis?.id) {
          setSelectedRepoId(String(workspace.activeAnalysis.id));
        } else if (repos.length > 0) {
          setSelectedRepoId(String(repos[0].id));
        }
      }

      const execParam = searchParams.get("exec");
      if (execParam) {
        const target = safeExecs.find((e: AgentExecution) => e.id === Number(execParam));
        if (target) {
          setSelectedExecution(target);
        } else {
          const single = await api.getAgentExecution(Number(execParam)).catch(() => null);
          if (single) setSelectedExecution(single);
        }
      } else if (safeExecs.length > 0 && !selectedExecution) {
        setSelectedExecution(safeExecs[0]);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load autonomous agent console");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadInitialData();
  }, []);

  // Poll backend while selected execution (or any execution) is running
  useEffect(() => {
    const activeRunning =
      selectedExecution?.status === "running"
        ? selectedExecution.id
        : executions.find((e) => e.status === "running")?.id;
    if (!activeRunning) return;

    const timer = setInterval(async () => {
      try {
        const latest = await api.getAgentExecution(activeRunning);
        setExecutions((prev) => {
          const exists = prev.some((e) => e.id === latest.id);
          return exists ? prev.map((e) => (e.id === latest.id ? latest : e)) : [latest, ...prev];
        });
        setSelectedExecution((prev) => (prev?.id === latest.id ? latest : prev));
      } catch {
        // ignore transient poll errors
      }
    }, 800);

    return () => clearInterval(timer);
  }, [selectedExecution?.id, selectedExecution?.status, executions]);

  const handleLaunchAgent = async () => {
    if (!selectedRepoId) {
      setError("Select an analyzed repository first, or analyze/ingest one in Repository Analyzer.");
      return;
    }
    setLaunching(true);
    setError(null);
    try {
      const repo = historyRepos.find((r) => String(r.id) === selectedRepoId);
      const started = await api.runAgentWorkflow({
        project_name: repo?.project_name || `Repository #${selectedRepoId}`,
        analysis_id: Number(selectedRepoId),
        async_mode: true,
      });
      const initialExec = await api.getAgentExecution(started.execution_id);
      setExecutions((prev) => [initialExec, ...prev.filter((e) => e.id !== initialExec.id)]);
      setSelectedExecution(initialExec);
      setSearchParams({ exec: String(initialExec.id) });
    } catch (err: any) {
      setError(err?.message || "Failed to launch autonomous agent");
    } finally {
      setLaunching(false);
    }
  };

  const handleCancelExecution = async (executionId: number) => {
    setError(null);
    try {
      const updated = await api.cancelAgentExecution(executionId);
      setExecutions((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
      setSelectedExecution((prev) => (prev?.id === updated.id ? updated : prev));
    } catch (err: any) {
      setError(err?.message || "Failed to cancel execution");
    }
  };

  const filteredExecutions = executions.filter((e) => {
    if (statusFilter !== "ALL" && e.status !== statusFilter) return false;
    if (search && !e.project_name.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "completed":
        return "border-emerald-500/30 bg-emerald-500/10 text-emerald-300";
      case "failed":
        return "border-red-500/30 bg-red-500/10 text-red-300";
      case "running":
        return "border-accentBlue/30 bg-accentBlue/10 text-blue-300";
      case "queued":
        return "border-slate-500/30 bg-slate-500/10 text-slate-300";
      case "cancelled":
        return "border-amber-500/30 bg-amber-500/10 text-amber-300";
      default:
        return "border-border bg-panel text-slate-300";
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case "completed":
        return <CheckCircle2 className="h-4 w-4 text-emerald-400" />;
      case "failed":
        return <AlertCircle className="h-4 w-4 text-red-400" />;
      case "running":
        return <Play className="h-4 w-4 text-blue-400 animate-pulse" />;
      case "queued":
        return <Clock className="h-4 w-4 text-slate-400" />;
      case "cancelled":
        return <X className="h-4 w-4 text-amber-400" />;
      default:
        return <Play className="h-4 w-4 text-slate-400" />;
    }
  };

  const formatSteps = (stepDetails: string | null): AgentStepDetail[] => {
    if (!stepDetails) return [];
    try {
      return JSON.parse(stepDetails);
    } catch {
      return [];
    }
  };

  if (loading) {
    return <div className="text-sm text-slate-400">Loading autonomous agent console...</div>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Autonomous Agent Console & History</h1>
          <p className="text-xs text-slate-400">
            Launch end-to-end audits (Repository → Dependency Analysis → Bug Detection → RCA → Reproduction → Patch Sets → Sandbox Verification).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => navigate("/dashboard/analyzer")}>
            Ingest Repository
          </Button>
          <Button variant="outline" size="sm" onClick={loadInitialData}>
            Refresh
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-300">
          {error}
        </div>
      )}

      {/* Launch Autonomous Agent Card */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[240px]">
            <label className="mb-1 block text-[11px] font-medium text-slate-400">
              Select Analyzed Repository
            </label>
            <Select
              className="w-full"
              value={selectedRepoId}
              onChange={(e) => setSelectedRepoId(e.target.value)}
            >
              {historyRepos.length === 0 ? (
                <option value="">No analyzed repositories yet — ingest one first</option>
              ) : (
                historyRepos.map((repo) => (
                  <option key={repo.id} value={String(repo.id)}>
                    #{repo.id} — {repo.project_name} ({repo.files_count} file(s), {repo.total_issues} issue(s))
                  </option>
                ))
              )}
            </Select>
          </div>
          <Button
            onClick={handleLaunchAgent}
            disabled={launching || !selectedRepoId}
          >
            <Bot className="h-4 w-4" />{" "}
            {launching ? "Starting Agent..." : "Run Autonomous Agent"}
          </Button>
        </div>

        {sandboxStatus && (
          <div className="border-t border-border pt-2.5 text-[11px] text-slate-400 space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-1.5">
                {sandboxStatus.isolation_mode === "docker_container" ? (
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                ) : (
                  <ShieldAlert className="h-3.5 w-3.5 text-amber-400" />
                )}
                Sandbox mode: <span className="font-mono text-slate-200">{sandboxStatus.isolation_mode}</span>
                {" • "}Env: <span className="font-mono text-slate-200">{sandboxStatus.env_isolation}</span>
                {" • "}Pytest config isolated: <span className="font-mono text-slate-200">{String(Boolean(sandboxStatus.python_config_isolated))}</span>
                {" • "}JS/TS sandbox: <span className="font-mono text-slate-200">{sandboxStatus.js_ts_sandbox_execution ? "enabled" : "UNSUPPORTED"}</span>
                {" • "}Timeout: {sandboxStatus.timeout_seconds}s
              </span>
            </div>
            {(sandboxStatus.limitations || []).map((lim: string, idx: number) => (
              <p key={idx} className="text-[10px] text-amber-300/90">
                • {lim}
              </p>
            ))}
          </div>
        )}
      </Card>

      {/* Filters */}
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex-1 min-w-[200px] relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-500" />
            <Input
              placeholder="Search by project name..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-10"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-border bg-canvas px-3 py-2 text-sm text-slate-100"
          >
            <option value="ALL">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="running">Running</option>
            <option value="failed">Failed</option>
            <option value="queued">Queued</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </div>
      </Card>

      {/* Executions List */}
      <div className="space-y-3">
        {filteredExecutions.length === 0 ? (
          <Card className="p-6 text-center text-xs text-slate-400">
            No agent executions found. Select an analyzed repository above and click{" "}
            <span className="font-semibold text-slate-200">Run Autonomous Agent</span>.
          </Card>
        ) : (
          filteredExecutions.map((exec) => {
            const steps = formatSteps(exec.step_details);
            const rcaStep = steps.find((s) => s.detail?.root_cause_reports);
            const reproStep = steps.find((s) => s.detail?.reproduction);
            const finalStep = steps.find((s) => s.detail?.patch_set_id !== undefined);
            const isSelected = selectedExecution?.id === exec.id;

            return (
              <div
                key={exec.id}
                className={`rounded-xl border p-4 transition-colors cursor-pointer ${
                  isSelected
                    ? "border-accentCyan bg-accentCyan/5"
                    : "border-border bg-surface/80 hover:border-slate-600"
                }`}
                onClick={() => setSelectedExecution(isSelected ? null : exec)}
              >
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex items-start gap-4">
                    <div className="flex-shrink-0">{getStatusIcon(exec.status)}</div>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-semibold text-slate-100">{exec.project_name}</p>
                        <Badge className={getStatusBadge(exec.status)}>
                          {exec.status.toUpperCase()}
                        </Badge>
                        <span className="text-xs text-slate-400">
                          {exec.progress_percent}% • {exec.current_step}
                        </span>
                      </div>
                      <div className="mt-2 h-1.5 w-64 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full bg-accentCyan transition-all"
                          style={{ width: `${Math.min(100, Math.max(0, exec.progress_percent))}%` }}
                        />
                      </div>
                      <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-400">
                        <span>Issues: {exec.total_issues_detected}</span>
                        <span>Patches: {exec.patches_generated}</span>
                        <span>Verified: {exec.patches_verified}</span>
                        <span>Created: {new Date(exec.created_at).toLocaleString()}</span>
                      </div>
                      {exec.error_message && (
                        <p className="mt-2 text-xs text-red-400">Error: {exec.error_message}</p>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                    {exec.status === "running" && (
                      <Button
                        variant="danger"
                        size="sm"
                        onClick={() => handleCancelExecution(exec.id)}
                      >
                        Cancel
                      </Button>
                    )}
                    {exec.analysis_id && (
                      <>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => navigate(`/dashboard/patch-review/${exec.analysis_id}`)}
                        >
                          Review Patches
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => navigate("/dashboard/verification-report")}
                        >
                          Verifications
                        </Button>
                      </>
                    )}
                    {isSelected && <ChevronRight className="h-5 w-5 text-accentCyan" />}
                  </div>
                </div>

                {isSelected && (
                  <div className="mt-4 pt-4 border-t border-border space-y-4">
                    <div>
                      <p className="text-xs font-medium text-slate-300 mb-2">Execution Stages</p>
                      <div className="space-y-1.5">
                        {steps.map((step, idx) => (
                          <div key={idx} className="flex items-center gap-2 text-xs text-slate-400">
                            <span
                              className={
                                step.status === "completed"
                                  ? "text-emerald-400"
                                  : step.status === "failed"
                                  ? "text-red-400"
                                  : step.status === "in_progress"
                                  ? "text-blue-400"
                                  : "text-slate-500"
                              }
                            >
                              {step.status === "completed" && <CheckCircle2 className="h-3.5 w-3.5" />}
                              {step.status === "failed" && <AlertCircle className="h-3.5 w-3.5" />}
                              {step.status === "in_progress" && <Play className="h-3.5 w-3.5 animate-pulse" />}
                              {step.status === "pending" && <Clock className="h-3.5 w-3.5" />}
                            </span>
                            <span className="font-mono text-slate-200">{step.step}:</span>
                            <span>{step.message}</span>
                          </div>
                        ))}
                      </div>
                    </div>

                    {reproStep?.detail?.reproduction && (
                      <div className="rounded-lg border border-border bg-canvas/70 p-3 text-xs space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="font-semibold text-slate-200 flex items-center gap-1.5">
                            <Terminal className="h-3.5 w-3.5 text-accentCyan" /> Sandbox Error Reproduction
                          </p>
                          <Badge className="border-border bg-panel text-slate-200">
                            {reproStep.detail.reproduction.reproduction_status ||
                              (reproStep.detail.reproduction.reproduced ? "REPRODUCED" : "NOT_REPRODUCED")}
                          </Badge>
                        </div>
                        <p className="text-slate-400">
                          Command: <span className="font-mono text-slate-200">{reproStep.detail.reproduction.command}</span>
                          {" • "}Exit Code: <span className="font-mono">{reproStep.detail.reproduction.exit_code}</span>
                          {" • "}Mode: <span className="font-mono">{reproStep.detail.reproduction.isolation_mode || "subprocess_tempdir"}</span>
                        </p>
                        <p className="text-slate-300">{reproStep.detail.reproduction.summary}</p>
                        {(reproStep.detail.reproduction.stdout || reproStep.detail.reproduction.stderr) && (
                          <pre className="max-h-36 overflow-auto rounded bg-slate-950/80 p-2 font-mono text-[10px] text-slate-300">
                            {reproStep.detail.reproduction.stdout || reproStep.detail.reproduction.stderr}
                          </pre>
                        )}
                      </div>
                    )}

                    {rcaStep?.detail?.root_cause_reports && rcaStep.detail.root_cause_reports.length > 0 && (
                      <div className="rounded-lg border border-border bg-canvas/70 p-3 text-xs space-y-2">
                        <p className="font-semibold text-slate-200">Root Cause Reports (Dependency-Grounded)</p>
                        {rcaStep.detail.root_cause_reports.map((rca: any, i: number) => (
                          <div key={i} className="border-t border-border/60 pt-2 first:border-none first:pt-0 space-y-0.5">
                            <p className="font-medium text-slate-100">
                              {rca.title} ({rca.file_path}:L{rca.line_number})
                            </p>
                            {rca.symptom && <p className="text-slate-400">Symptom: {rca.symptom}</p>}
                            <p className="text-slate-300">Cause: {rca.underlying_cause}</p>
                            {rca.execution_path && (
                              <p className="text-[11px] font-mono text-slate-400">
                                Dependency path: {rca.execution_path}
                              </p>
                            )}
                            {rca.related_files?.length > 0 && (
                              <p className="text-[11px] text-slate-400">
                                Related files: <span className="font-mono">{rca.related_files.join(", ")}</span>
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    {finalStep?.detail?.patch_set_id && (
                      <div className="text-xs text-slate-300">
                        Coordinated Multi-File Patch Set #{finalStep.detail.patch_set_id} generated — verification:{" "}
                        <span className="font-semibold text-accentCyan">{finalStep.detail.patch_set_status}</span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
