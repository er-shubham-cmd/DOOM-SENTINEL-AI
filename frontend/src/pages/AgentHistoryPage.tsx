import React, { useEffect, useState } from "react";
import {
  Play,
  CheckCircle2,
  AlertCircle,
  Clock,
  ChevronLeft,
  ChevronRight,
  X,
  FileText,
  Search,
} from "lucide-react";
import { Badge, Button, Card, Input } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

interface AgentExecution {
  id: number;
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
  const { user } = useAuth();
  const [executions, setExecutions] = useState<AgentExecution[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [selectedExecution, setSelectedExecution] = useState<AgentExecution | null>(null);

  useEffect(() => {
    fetchExecutions();
  }, []);

  const fetchExecutions = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listAgentExecutions();
      setExecutions(res);
    } catch (err: any) {
      setError(err?.message || "Failed to load agent history");
    } finally {
      setLoading(false);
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

  const formatSteps = (stepDetails: string | null) => {
    if (!stepDetails) return [];
    try {
      return JSON.parse(stepDetails);
    } catch {
      return [];
    }
  };

  if (loading) {
    return <div className="text-sm text-slate-400">Loading agent history...</div>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Agent Execution History</h1>
          <p className="text-xs text-slate-400">
            Autonomous workflow runs: Repository → Scan → Bug Detection → Root Cause → Patches →
            Verification → Report.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={fetchExecutions}>
          Refresh
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-300">
          {error}
        </div>
      )}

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

      <div className="space-y-3">
        {filteredExecutions.length === 0 ? (
          <Card className="p-6 text-center text-xs text-slate-400">
            No agent executions found. Start a workflow from the Repository Analyzer.
          </Card>
        ) : (
          filteredExecutions.map((exec) => (
            <div
              key={exec.id}
              className={`rounded-xl border p-4 transition-colors ${
                selectedExecution?.id === exec.id
                  ? "border-accentCyan bg-accentCyan/5"
                  : "hover:border-slate-600"
              } cursor-pointer`}
              onClick={() => setSelectedExecution(selectedExecution?.id === exec.id ? null : exec)}
            >
              <Card className="p-0 border-none bg-transparent">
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
                  {selectedExecution?.id === exec.id && (
                    <ChevronRight className="h-5 w-5 text-accentCyan" />
                  )}
                </div>

                {selectedExecution?.id === exec.id && (
                  <div className="mt-4 pt-4 border-t border-border">
                    <p className="text-xs font-medium text-slate-300 mb-2">Execution Steps</p>
                    <div className="space-y-1">
                      {formatSteps(exec.step_details).map((step: any, idx: number) => (
                        <div
                          key={idx}
                          className="flex items-center gap-2 text-xs text-slate-400"
                        >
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
                            {step.status === "completed" && (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            )}
                            {step.status === "failed" && (
                              <AlertCircle className="h-3.5 w-3.5" />
                            )}
                            {step.status === "in_progress" && (
                              <Play className="h-3.5 w-3.5 animate-pulse" />
                            )}
                            {step.status === "pending" && (
                              <Clock className="h-3.5 w-3.5" />
                            )}
                          </span>
                          <span className="font-mono text-slate-300">{step.step}</span>
                          <span>{step.message}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </Card>
            </div>
          ))
        )}
      </div>
    </div>
  );
}