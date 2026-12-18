import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Eye, FileDown, Search, Trash2 } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Input, Select } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

export function HistoryPage() {
  const { setWorkspace } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [language, setLanguage] = useState("all");
  const [severity, setSeverity] = useState("all");
  const [actionError, setActionError] = useState<string | null>(null);

  const { data, isLoading, error: queryError } = useQuery({
    queryKey: ["history-list", search, language, severity],
    queryFn: () => api.listHistory({ search, language, severity }),
  });

  const openReport = async (id: number) => {
    setActionError(null);
    try {
      const detail = await api.getAnalysis(id);
      const stored = detail.code_versions[0]?.original_code_stored;
      setWorkspace((prev) => ({
        ...prev,
        activeAnalysis: detail,
        filename: detail.filename,
        language: detail.language,
        code: stored ?? prev.code,
      }));
      navigate("/dashboard/reports");
    } catch (err: any) {
      setActionError(err?.message || "Failed to load analysis report");
    }
  };

  const handleDownload = async (id: number) => {
    setActionError(null);
    try {
      await api.downloadReport(id, "pdf");
    } catch (err: any) {
      setActionError(err?.message || "Failed to download PDF report");
    }
  };

  const deleteItem = async (id: number) => {
    setActionError(null);
    try {
      await api.deleteHistoryItem(id);
      await queryClient.invalidateQueries({ queryKey: ["history-list"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
    } catch (err: any) {
      setActionError(err?.message || "Failed to delete analysis");
    }
  };

  const clearAll = async () => {
    setActionError(null);
    try {
      await api.clearHistory();
      await queryClient.invalidateQueries({ queryKey: ["history-list"] });
      await queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
    } catch (err: any) {
      setActionError(err?.message || "Failed to clear history");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Analysis History</h1>
          <p className="text-xs text-slate-400">
            Search, filter, reopen reports, or remove saved analysis records.
          </p>
        </div>
        {data && data.total > 0 && (
          <Button variant="danger" size="sm" onClick={clearAll}>
            <Trash2 className="h-3.5 w-3.5" /> Clear History
          </Button>
        )}
      </div>

      <ErrorBanner message={actionError || (queryError as Error)?.message || null} />

      <Card className="grid gap-3 p-4 md:grid-cols-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <Input
            className="pl-9"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by filename or project..."
          />
        </div>
        <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="all">All Languages</option>
          <option value="python">Python</option>
          <option value="javascript">JavaScript</option>
          <option value="typescript">TypeScript</option>
          <option value="java">Java</option>
          <option value="cpp">C++</option>
          <option value="c">C</option>
          <option value="go">Go</option>
          <option value="php">PHP</option>
        </Select>
        <Select value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="all">All Severities</option>
          <option value="critical">Has Critical Issues</option>
          <option value="high">Has High Issues</option>
          <option value="medium">Has Medium Issues</option>
          <option value="low">Has Low Issues</option>
        </Select>
      </Card>

      {isLoading ? (
        <div className="text-xs text-slate-400">Loading history...</div>
      ) : !data || data.items.length === 0 ? (
        <Card className="p-8 text-center text-xs text-slate-400">
          No matching analysis records found.
        </Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-panel/70 text-slate-400">
              <tr>
                <th className="px-4 py-3">File / Project</th>
                <th className="px-4 py-3">Language</th>
                <th className="px-4 py-3">Issues</th>
                <th className="px-4 py-3">Quality</th>
                <th className="px-4 py-3">Date</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.items.map((item) => (
                <tr key={item.id} className="hover:bg-panel/40">
                  <td className="px-4 py-3">
                    <p className="font-mono font-semibold text-slate-100">{item.filename}</p>
                    <p className="text-slate-400">{item.project_name}</p>
                  </td>
                  <td className="px-4 py-3 uppercase text-accentCyan">{item.language}</td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1.5">
                      <Badge>{item.total_issues} total</Badge>
                      {item.critical_count > 0 && (
                        <Badge className="border-red-500/30 bg-red-500/15 text-red-400">
                          {item.critical_count} crit
                        </Badge>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3 font-semibold text-slate-100">{item.quality_score}/100</td>
                  <td className="px-4 py-3 text-slate-400">
                    {new Date(item.created_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex justify-end gap-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => navigate(`/dashboard/patch-review/${item.id}`)}
                      >
                        Patches
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => openReport(item.id)}>
                        <Eye className="h-3.5 w-3.5" /> Open
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => void handleDownload(item.id)}
                      >
                        <FileDown className="h-3.5 w-3.5" /> PDF
                      </Button>
                      <Button size="sm" variant="danger" onClick={() => deleteItem(item.id)}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
