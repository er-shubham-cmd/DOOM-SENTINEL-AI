import React, { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  Bot,
  Bug,
  CheckCircle2,
  Code2,
  FileUp,
  GitBranch,
  Play,
  Sparkles,
  Trash2,
} from "lucide-react";
import { CodeEditorPane } from "@/components/CodeEditorPane";
import { FileUploadZone, SelectedSourceFile } from "@/components/FileUploadZone";
import { Badge, Button, Card, Input, Select } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import { severityColor, sourceLabel } from "@/utils/cn";
import { EXAMPLE_SNIPPETS, LANGUAGE_META, SupportedLanguage } from "@/utils/examples";

export function AnalyzerPage() {
  const { workspace, setWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const [inputMode, setInputMode] = useState<"paste" | "upload" | "git">("paste");
  const [analysisType, setAnalysisType] = useState("full");
  const [includeAi, setIncludeAi] = useState(true);
  const [projectName, setProjectName] = useState("Workspace Analysis");
  const [gitRepoUrl, setGitRepoUrl] = useState("");
  const [gitBranch, setGitBranch] = useState("");
  const [selectedFiles, setSelectedFiles] = useState<SelectedSourceFile[]>([]);
  const [zipArchive, setZipArchive] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [agentStarting, setAgentStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLanguageChange = (nextLang: string) => {
    const meta = LANGUAGE_META[nextLang as SupportedLanguage];
    setWorkspace((prev) => ({
      ...prev,
      language: nextLang,
      filename: meta ? meta.defaultFilename : prev.filename,
    }));
  };

  const handleLoadExample = () => {
    const lang = (workspace.language as SupportedLanguage) || "python";
    const meta = LANGUAGE_META[lang] || LANGUAGE_META.python;
    setWorkspace((prev) => ({
      ...prev,
      code: EXAMPLE_SNIPPETS[lang] || EXAMPLE_SNIPPETS.python,
      filename: meta.defaultFilename,
      selectedLine: null,
    }));
  };

  const handleClearAll = () => {
    setSelectedFiles([]);
    setZipArchive(null);
    setError(null);
    setWorkspace((prev) => ({
      ...prev,
      code: "",
      activeAnalysis: null,
      selectedLine: null,
    }));
  };

  const handleAnalyze = async () => {
    setError(null);
    setLoading(true);
    try {
      let result;
      if (inputMode === "git") {
        if (!gitRepoUrl.trim()) {
          throw new Error("Please enter a public GitHub repository URL (e.g. https://github.com/owner/repo).");
        }
        const gitRes = await api.analyzeGitRepo({
          repo_url: gitRepoUrl.trim(),
          branch: gitBranch.trim() || undefined,
          analysis_type: analysisType,
          include_ai: includeAi,
          store_source_code: true,
        });
        result = gitRes.analysis;
      } else if (inputMode === "upload") {
        if (zipArchive) {
          const form = new FormData();
          form.append("archive", zipArchive);
          form.append("project_name", projectName);
          form.append("analysis_type", analysisType);
          form.append("include_ai", String(includeAi));
          const res = await api.uploadProject(form);
          if ("job_id" in res) {
            let job = res;
            while (job.status === "queued" || job.status === "running") {
              await new Promise((r) => setTimeout(r, 700));
              job = await api.getJobStatus(job.job_id);
            }
            if (job.status === "failed" || !job.analysis_id) {
              throw new Error(job.error || "Background project analysis failed");
            }
            result = await api.getAnalysis(job.analysis_id);
          } else {
            result = res;
          }
        } else if (selectedFiles.length === 1) {
          const form = new FormData();
          form.append("file", selectedFiles[0].file);
          form.append("language", workspace.language || selectedFiles[0].language);
          form.append("project_name", projectName);
          form.append("analysis_type", analysisType);
          form.append("include_ai", String(includeAi));
          result = await api.uploadFile(form);
        } else if (selectedFiles.length > 1) {
          const form = new FormData();
          selectedFiles.forEach((f) => form.append("files", f.file));
          form.append("project_name", projectName);
          form.append("analysis_type", analysisType);
          form.append("include_ai", String(includeAi));
          const res = await api.uploadProject(form);
          if ("job_id" in res) {
            let job = res;
            while (job.status === "queued" || job.status === "running") {
              await new Promise((r) => setTimeout(r, 700));
              job = await api.getJobStatus(job.job_id);
            }
            if (job.status === "failed" || !job.analysis_id) {
              throw new Error(job.error || "Background project analysis failed");
            }
            result = await api.getAnalysis(job.analysis_id);
          } else {
            result = res;
          }
        } else {
          throw new Error("Please select one or more source files or a .zip archive to analyze.");
        }
      } else {
        if (!workspace.code.trim()) {
          throw new Error("Please paste or load source code in the editor first.");
        }
        result = await api.analyzeCode({
          code: workspace.code,
          language: workspace.language,
          filename: workspace.filename,
          project_name: projectName,
          analysis_type: analysisType,
          include_ai: includeAi,
        });
      }

      setWorkspace((prev) => ({
        ...prev,
        activeAnalysis: result,
        language: result.language,
        filename: result.filename,
        selectedLine: result.issues[0]?.line_number ?? null,
      }));
      await queryClient.invalidateQueries({ queryKey: ["dashboard-stats"] });
      await queryClient.invalidateQueries({ queryKey: ["history-list"] });
      return result;
    } catch (err: any) {
      setError(err?.message || "Analysis failed");
      return null;
    } finally {
      setLoading(false);
    }
  };

  const handleRunAutonomousAgent = async () => {
    setError(null);
    setAgentStarting(true);
    try {
      const pasteFiles =
        inputMode === "paste" && workspace.code.trim()
          ? [
              {
                file_path: workspace.filename || "snippet.py",
                code: workspace.code,
                language: workspace.language,
              },
            ]
          : undefined;

      let targetAnalysis = workspace.activeAnalysis;
      if (!targetAnalysis && !pasteFiles) {
        targetAnalysis = await handleAnalyze();
        if (!targetAnalysis) {
          return;
        }
      }

      const runRes = await api.runAgentWorkflow({
        project_name: targetAnalysis?.project_name || projectName,
        analysis_id: pasteFiles ? undefined : targetAnalysis?.id,
        files: pasteFiles,
        analysis_type: analysisType,
        include_ai: includeAi,
        store_source_code: true,
        async_mode: true,
      });
      navigate(`/dashboard/agent-history?exec=${runRes.execution_id}`);
    } catch (err: any) {
      setError(err?.message || "Failed to launch autonomous agent");
    } finally {
      setAgentStarting(false);
    }
  };

  const active = workspace.activeAnalysis;

  return (
    <div className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-slate-50">Code Analysis Workspace</h1>
          <p className="text-xs text-slate-400">
            Upload single/multi-file projects or edit directly in Monaco for 4-layer hybrid analysis.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant={inputMode === "paste" ? "primary" : "outline"}
            size="sm"
            onClick={() => {
              setInputMode("paste");
              setError(null);
            }}
          >
            <Code2 className="h-4 w-4" /> Paste Code
          </Button>
          <Button
            variant={inputMode === "upload" ? "primary" : "outline"}
            size="sm"
            onClick={() => {
              setInputMode("upload");
              setError(null);
            }}
          >
            <FileUp className="h-4 w-4" /> Upload Code
          </Button>
          <Button
            variant={inputMode === "git" ? "primary" : "outline"}
            size="sm"
            onClick={() => {
              setInputMode("git");
              setError(null);
            }}
          >
            <GitBranch className="h-4 w-4" /> GitHub Repo URL
          </Button>
        </div>
      </div>

      {/* Analysis Controls */}
      <Card className="min-w-0 p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-5">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-400">Project Name</label>
            <Input
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              placeholder="Project Name"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-400">Filename</label>
            <Input
              value={workspace.filename}
              onChange={(e) =>
                setWorkspace((prev) => ({ ...prev, filename: e.target.value }))
              }
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-400">Language</label>
            <Select
              className="w-full"
              value={workspace.language}
              onChange={(e) => handleLanguageChange(e.target.value)}
            >
              {Object.entries(LANGUAGE_META).map(([key, meta]) => (
                <option key={key} value={key}>
                  {meta.label}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-400">Analysis Type</label>
            <Select
              className="w-full"
              value={analysisType}
              onChange={(e) => setAnalysisType(e.target.value)}
            >
              <option value="full">Full Hybrid Audit</option>
              <option value="bugs">Bug Detection</option>
              <option value="security">Security Vulnerability Scan</option>
              <option value="performance">Performance & Complexity</option>
            </Select>
          </div>
          <div className="flex items-end gap-2">
            <Button onClick={handleAnalyze} disabled={loading || agentStarting} className="flex-1">
              <Play className="h-4 w-4" /> {loading ? "Analyzing..." : "Analyze Code"}
            </Button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={includeAi}
              onChange={(e) => setIncludeAi(e.target.checked)}
              className="rounded border-border"
            />
            Include contextual AI suspicion layer when configured (offline static + ML always run)
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="primary"
              size="sm"
              onClick={handleRunAutonomousAgent}
              disabled={loading || agentStarting}
            >
              <Bot className="h-3.5 w-3.5" />{" "}
              {agentStarting ? "Launching Agent..." : "Run Autonomous Agent"}
            </Button>
            <Button type="button" variant="secondary" size="sm" onClick={handleLoadExample}>
              <Sparkles className="h-3.5 w-3.5 text-accentCyan" /> Example Code
            </Button>
            <Button type="button" variant="danger" size="sm" onClick={handleClearAll}>
              <Trash2 className="h-3.5 w-3.5" /> Clear All
            </Button>
          </div>
        </div>
      </Card>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 min-w-0 gap-6 xl:grid-cols-12">
        <div className="min-w-0 xl:col-span-7 space-y-4">
          {inputMode === "git" ? (
            <Card className="p-5 space-y-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                  <GitBranch className="h-4 w-4 text-accentCyan" /> Public GitHub Repository Ingestion
                </h2>
                <p className="mt-1 text-xs text-slate-400">
                  Shallow-clones public HTTPS GitHub repositories without hooks or submodules, pins the commit SHA, and runs repository intelligence.
                </p>
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <div className="md:col-span-2">
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Repository URL (HTTPS)
                  </label>
                  <Input
                    value={gitRepoUrl}
                    onChange={(e) => setGitRepoUrl(e.target.value)}
                    placeholder="https://github.com/owner/repository"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-400">
                    Branch (optional)
                  </label>
                  <Input
                    value={gitBranch}
                    onChange={(e) => setGitBranch(e.target.value)}
                    placeholder="default branch"
                  />
                </div>
              </div>
              {active?.summary?.git_metadata && (
                <div className="rounded-lg border border-accentCyan/30 bg-accentCyan/5 p-3 text-xs text-slate-200 space-y-1">
                  <p className="font-semibold text-accentCyan">Ingested Repository Metadata</p>
                  <p>
                    Repo: <span className="font-mono">{active.summary.git_metadata.owner}/{active.summary.git_metadata.repo_name}</span> • Branch:{" "}
                    <span className="font-mono">{active.summary.git_metadata.branch}</span>
                  </p>
                  <p>
                    Pinned Commit: <span className="font-mono">{active.summary.git_metadata.commit_sha}</span>
                  </p>
                </div>
              )}
            </Card>
          ) : inputMode === "upload" ? (
            <FileUploadZone
              selectedFiles={selectedFiles}
              zipArchive={zipArchive}
              onFilesSelected={(files, preview) => {
                setSelectedFiles(files);
                if (preview) {
                  setWorkspace((prev) => ({
                    ...prev,
                    code: preview.code,
                    filename: preview.filename,
                    language: preview.language,
                  }));
                }
              }}
              onZipSelected={setZipArchive}
              onClearAll={handleClearAll}
            />
          ) : (
            <CodeEditorPane
              code={workspace.code}
              language={workspace.language}
              filename={workspace.filename}
              highlightLine={workspace.selectedLine}
              onChange={(val) => setWorkspace((prev) => ({ ...prev, code: val }))}
              onClear={() => setWorkspace((prev) => ({ ...prev, code: "", selectedLine: null }))}
            />
          )}
        </div>

        {/* Live Findings Sidebar */}
        <div className="min-w-0 xl:col-span-5">
          <Card className="flex h-full min-w-0 flex-col overflow-hidden">
            <div className="border-b border-border px-5 py-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-100">Analysis Results</h2>
                {active && (
                  <Badge className="border-accentCyan/30 bg-accentCyan/10 text-accentCyan">
                    Quality: {active.quality_score}/100
                  </Badge>
                )}
              </div>
              {active && (
                <div className="mt-2 space-y-1.5">
                  <div className="flex flex-wrap gap-2 text-[11px] text-slate-400">
                    <span>ML Risk: {active.ml_risk_score ?? 0}%</span>
                    <span>•</span>
                    <span>Files: {active.files_count}</span>
                    <span>•</span>
                    <span>Lines: {active.lines_analyzed}</span>
                    <span>•</span>
                    <span>AI: {active.summary?.ai_provider_used || "offline"}</span>
                  </div>
                  {(active.summary?.frameworks?.length > 0 || active.summary?.test_files?.length > 0) && (
                    <div className="flex flex-wrap gap-2 text-[10px] text-slate-400">
                      {active.summary?.frameworks?.length > 0 && (
                        <span>Frameworks: {active.summary.frameworks.join(", ")}</span>
                      )}
                      {active.summary?.test_files?.length > 0 && (
                        <span>• Tests: {active.summary.test_files.length} file(s)</span>
                      )}
                    </div>
                  )}
                  {active.summary?.language_execution_support && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {Object.entries(active.summary.language_execution_support).map(([lang, info]: [string, any]) => (
                        <span
                          key={lang}
                          className="rounded border border-border bg-canvas/70 px-2 py-0.5 text-[10px] text-slate-300"
                          title={info?.limitations || ""}
                        >
                          {lang}: {info?.sandbox_test_execution ? `sandbox(${info?.test_runner})` : "static-only (sandbox unsupported)"}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {!active ? (
              <div className="flex flex-1 flex-col items-center justify-center p-8 text-center text-xs text-slate-400">
                <Bug className="mb-3 h-8 w-8 text-slate-600" />
                Run <span className="mx-1 font-semibold text-slate-200">Analyze Code</span> to inspect
                static diagnostics, security warnings, ML risk score, and AI suspicions.
              </div>
            ) : (
              <div className="flex-1 space-y-3 overflow-y-auto p-4 max-h-[500px]">
                {active.issues.length === 0 ? (
                  <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs text-emerald-300">
                    <CheckCircle2 className="h-4 w-4" />
                    No issues detected by active analyzers!
                  </div>
                ) : (
                  active.issues.map((issue) => (
                    <button
                      key={issue.id}
                      onClick={() => {
                        setInputMode("paste");
                        setWorkspace((prev) => ({ ...prev, selectedLine: issue.line_number }));
                      }}
                      className="w-full rounded-xl border border-border bg-canvas/80 p-3.5 text-left hover:border-accentBlue/40 transition-colors"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge className={severityColor(issue.severity)}>{issue.severity}</Badge>
                        <span className="font-mono text-[11px] text-slate-400">
                          {issue.file_path}:L{issue.line_number}
                        </span>
                      </div>
                      <p className="mt-2 text-xs font-semibold text-slate-100">{issue.title}</p>
                      <p className="mt-1 text-[11px] text-slate-400">{issue.description}</p>
                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400">
                        <span>{sourceLabel(issue.detection_source)}</span>
                        <span>Confidence: {Math.round(issue.confidence * 100)}%</span>
                      </div>
                    </button>
                  ))
                )}

                {active.issues.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => navigate("/dashboard/bugs")}
                    >
                      Inspect in Bug Detection
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => navigate("/dashboard/fixer")}
                    >
                      Generate Validated Fix
                    </Button>
                  </div>
                )}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
