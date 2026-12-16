import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  Code2,
  FileSearch,
  ShieldAlert,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge, Button, Card, CardHeader, ErrorBanner, StatCard } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

const SEV_COLORS: Record<string, string> = {
  Critical: "#ef4444",
  High: "#f97316",
  Medium: "#eab308",
  Low: "#38bdf8",
  Informational: "#94a3b8",
};

export function OverviewPage() {
  const { setWorkspace } = useAuth();
  const navigate = useNavigate();
  const [openError, setOpenError] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard-stats"],
    queryFn: () => api.dashboardStats(),
  });

  const openAnalysis = async (analysisId: number) => {
    setOpenError(null);
    try {
      const detail = await api.getAnalysis(analysisId);
      const stored = detail.code_versions[0]?.original_code_stored;
      setWorkspace((prev) => ({
        ...prev,
        activeAnalysis: detail,
        filename: detail.filename,
        language: detail.language,
        code: stored ?? prev.code,
      }));
      navigate("/dashboard/bugs");
    } catch (err: any) {
      setOpenError(err?.message || "Failed to load analysis");
    }
  };

  if (isLoading) {
    return <div className="text-sm text-slate-400">Loading real-time dashboard metrics...</div>;
  }

  if (error || !data) {
    return (
      <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">
        Failed to load dashboard statistics: {(error as Error)?.message}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Engineering Security & Quality Overview</h1>
          <p className="text-xs text-slate-400">
            Live metrics aggregated directly from your persisted analysis records.
          </p>
        </div>
        <Link to="/dashboard/analyzer">
          <Button>
            <Code2 className="h-4 w-4" /> New Code Analysis
          </Button>
        </Link>
      </div>

      <ErrorBanner message={openError} />

      {/* Stat Cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard
          label="Total Analyses"
          value={data.total_analyses}
          icon={<FileSearch className="h-5 w-5" />}
          accentClass="text-accentBlue"
        />
        <StatCard
          label="Detected Issues"
          value={data.total_detected_issues}
          icon={<ShieldAlert className="h-5 w-5" />}
          accentClass="text-amber-400"
        />
        <StatCard
          label="Critical Issues"
          value={data.critical_issues}
          icon={<AlertOctagon className="h-5 w-5" />}
          accentClass="text-red-400"
        />
        <StatCard
          label="Resolved Issues"
          value={data.resolved_issues}
          icon={<CheckCircle2 className="h-5 w-5" />}
          accentClass="text-emerald-400"
        />
        <StatCard
          label="Avg Quality Score"
          value={`${data.average_quality_score}/100`}
          icon={<Activity className="h-5 w-5" />}
          accentClass="text-accentCyan"
        />
      </div>

      {data.total_analyses === 0 ? (
        <Card className="p-8 text-center">
          <p className="text-base font-semibold text-slate-100">No analyses recorded yet</p>
          <p className="mt-1 text-xs text-slate-400">
            Upload a file or paste code in the Code Analyzer workspace to populate live severity,
            language, and quality trend charts.
          </p>
          <Link to="/dashboard/analyzer" className="mt-4 inline-block">
            <Button>Open Code Analyzer</Button>
          </Link>
        </Card>
      ) : (
        <>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader
                title="Bug Severity Distribution"
                subtitle="Confirmed static, security, and AI findings by severity"
              />
              <div className="h-64 p-4">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.severity_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2d47" />
                    <XAxis dataKey="severity" stroke="#94a3b8" fontSize={12} />
                    <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0e1523", borderColor: "#1f2d47", fontSize: "12px" }}
                    />
                    <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                      {data.severity_distribution.map((entry) => (
                        <Cell
                          key={entry.severity}
                          fill={SEV_COLORS[entry.severity] || "#3b82f6"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card>
              <CardHeader
                title="Code Quality Trend"
                subtitle="Daily average code quality score across analyses"
              />
              <div className="h-64 p-4">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data.quality_trend}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2d47" />
                    <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} />
                    <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={12} />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0e1523", borderColor: "#1f2d47", fontSize: "12px" }}
                    />
                    <Area
                      type="monotone"
                      dataKey="avg_quality_score"
                      stroke="#06b6d4"
                      fill="#06b6d4"
                      fillOpacity={0.2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-1">
              <CardHeader title="Language Distribution" subtitle="Analyzed runs per language" />
              <div className="space-y-3 p-5">
                {data.language_distribution.map((item) => (
                  <div
                    key={item.language}
                    className="flex items-center justify-between rounded-lg border border-border bg-canvas/70 px-3 py-2.5 text-xs"
                  >
                    <div>
                      <p className="font-semibold uppercase text-slate-100">{item.language}</p>
                      <p className="text-slate-400">Avg score: {item.avg_quality_score}/100</p>
                    </div>
                    <Badge>{item.count} runs</Badge>
                  </div>
                ))}
              </div>
            </Card>

            <Card className="lg:col-span-2">
              <CardHeader
                title="Recent Analysis Activity"
                subtitle="Click any run to inspect its findings"
                action={
                  <Link to="/dashboard/history" className="text-xs text-accentCyan hover:underline">
                    View All History
                  </Link>
                }
              />
              <div className="divide-y divide-border">
                {data.recent_analyses.map((item) => (
                  <button
                    key={item.analysis_id}
                    onClick={() => openAnalysis(item.analysis_id)}
                    className="flex w-full items-center justify-between px-5 py-3 text-left text-xs hover:bg-panel/50 transition-colors"
                  >
                    <div>
                      <p className="font-mono font-semibold text-slate-100">{item.filename}</p>
                      <p className="text-slate-400">
                        {item.project_name} • {item.language.toUpperCase()} •{" "}
                        {new Date(item.created_at).toLocaleString()}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {item.critical_count > 0 && (
                        <Badge className="border-red-500/30 bg-red-500/15 text-red-400">
                          {item.critical_count} critical
                        </Badge>
                      )}
                      <Badge>{item.total_issues} issues</Badge>
                      <Badge className="border-accentCyan/30 bg-accentCyan/10 text-accentCyan">
                        {item.quality_score}/100
                      </Badge>
                    </div>
                  </button>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
