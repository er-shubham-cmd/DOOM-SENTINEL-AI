import React, { useState } from "react";
import { Activity, Gauge, Zap } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge, Button, Card, CardHeader, ErrorBanner, StatCard } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import type { PerformanceResponse } from "@/types";
import { severityColor } from "@/utils/cn";

export function PerformancePage() {
  const { workspace } = useAuth();
  const [data, setData] = useState<PerformanceResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runPerf = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.performanceAnalyze({
        code: workspace.code,
        language: workspace.language,
        filename: workspace.filename,
      });
      setData(res);
    } catch (err: any) {
      setError(err?.message || "Performance analysis failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Performance & Complexity Analyzer</h1>
          <p className="text-xs text-slate-400">
            Theoretical Big-O complexity estimates, nested loop analysis, and optimization trade-offs.
          </p>
        </div>
        <Button onClick={runPerf} disabled={loading}>
          <Activity className="h-4 w-4" /> {loading ? "Analyzing..." : "Analyze Performance"}
        </Button>
      </div>

      <ErrorBanner message={error} />

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Est. Time Complexity"
              value={data.complexity.estimated_time_complexity}
              icon={<Gauge className="h-5 w-5" />}
            />
            <StatCard
              label="Est. Space Complexity"
              value={data.complexity.estimated_space_complexity}
              icon={<Zap className="h-5 w-5" />}
              accentClass="text-accentViolet"
            />
            <StatCard
              label="Max Loop Nesting"
              value={data.complexity.max_loop_nesting}
              icon={<Activity className="h-5 w-5" />}
              accentClass="text-amber-400"
            />
            <StatCard
              label="Cyclomatic Complexity"
              value={data.complexity.cyclomatic_complexity}
              icon={<Activity className="h-5 w-5" />}
              accentClass="text-accentBlue"
            />
          </div>

          <div className="rounded-xl border border-accentBlue/30 bg-accentBlue/10 px-4 py-3 text-xs text-slate-200">
            <strong>Measurement Transparency:</strong> {data.complexity.analysis_basis}{" "}
            {data.benchmark_note}
          </div>

          {data.benchmark_executed && data.benchmark_points.length > 0 && (
            <Card>
              <CardHeader title="Controlled Microbenchmark Comparison" />
              <div className="h-64 p-4">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.benchmark_points}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2d47" />
                    <XAxis dataKey="input_size" stroke="#94a3b8" />
                    <YAxis stroke="#94a3b8" />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="original_ms" stroke="#f97316" />
                    <Line type="monotone" dataKey="optimized_ms" stroke="#06b6d4" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          )}

          <div className="space-y-3">
            {data.findings.length === 0 ? (
              <Card className="p-5 text-xs text-emerald-300">
                No nested-loop or repeated-computation performance bottlenecks detected statically.
              </Card>
            ) : (
              data.findings.map((item, idx) => (
                <Card key={idx} className="p-5 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge className={severityColor(item.severity)}>{item.severity}</Badge>
                      <span className="text-sm font-semibold text-slate-100">{item.title}</span>
                    </div>
                    <span className="font-mono text-xs text-slate-400">Line {item.line_number}</span>
                  </div>
                  <p className="text-xs text-slate-300">{item.description}</p>
                  <div className="grid gap-2 text-xs sm:grid-cols-2">
                    <div className="rounded-lg border border-border bg-canvas p-2.5">
                      <span className="text-slate-400">Time:</span>{" "}
                      <span className="text-amber-300">{item.estimated_time_complexity}</span>
                    </div>
                    <div className="rounded-lg border border-border bg-canvas p-2.5">
                      <span className="text-slate-400">Space:</span>{" "}
                      <span className="text-accentCyan">{item.estimated_space_complexity}</span>
                    </div>
                  </div>
                  <p className="text-xs text-emerald-300">
                    <strong>Optimization:</strong> {item.suggested_optimization}
                  </p>
                  <p className="text-xs text-slate-400">
                    <strong>Trade-offs:</strong> {item.trade_offs}
                  </p>
                </Card>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );
}
