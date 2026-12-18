import type {
  AnalysisDetail,
  CapabilitiesResponse,
  DashboardStats,
  ExplainResponse,
  FixResponse,
  HistoryItem,
  Issue,
  PerformanceResponse,
  SecurityScanResponse,
  TestGenerateResponse,
  TokenResponse,
  User,
} from "@/types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");
const TOKEN_KEY = "acg_access_token";
const REQUEST_TIMEOUT_MS = 75000;

export class ApiError extends Error {
  status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers || {});
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      signal: init.signal ?? controller.signal,
    });
  } catch (err: any) {
    if (err?.name === "AbortError") {
      throw new ApiError(
        "Request timed out waiting for the backend server. On free-tier hosting, cold startup can take ~50 seconds — please retry."
      );
    }
    throw new ApiError(
      "Unable to connect to the backend API. On free-tier hosting, the server may still be waking up or blocking cross-origin requests — please retry in a few seconds."
    );
  } finally {
    clearTimeout(timeoutId);
  }

  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const err = await resp.json();
      if (err?.detail) {
        message = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      }
    } catch {
      // ignore non-json body
    }
    throw new ApiError(message, resp.status);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  warmup: async (): Promise<boolean> => {
    if (typeof fetch !== "function") return false;
    try {
      const resp = await fetch(`${API_BASE}/capabilities`);
      return resp.ok;
    } catch {
      return false;
    }
  },

  capabilities: () => request<CapabilitiesResponse>("/capabilities"),

  register: (payload: {
    username: string;
    email: string;
    password: string;
    full_name?: string;
    store_source_code?: boolean;
  }) =>
    request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { identifier: string; password: string }) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  logout: () => request<{ message: string }>("/auth/logout", { method: "POST" }),

  me: () => request<User>("/auth/me"),

  updateProfile: (payload: {
    full_name?: string;
    store_source_code?: boolean;
    preferred_ai_provider?: string;
  }) =>
    request<User>("/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  requestPasswordReset: (email: string) =>
    request<{ message: string; reset_token_preview: string | null; expires_in_minutes: number }>(
      "/auth/password-reset/request",
      { method: "POST", body: JSON.stringify({ email }) }
    ),

  confirmPasswordReset: (token: string, new_password: string) =>
    request<{ message: string }>("/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),

  dashboardStats: () => request<DashboardStats>("/dashboard/stats"),

  analyzeCode: (payload: {
    code: string;
    language: string;
    filename: string;
    project_name?: string;
    analysis_type?: string;
    include_ai?: boolean;
    store_source_code?: boolean;
  }) =>
    request<AnalysisDetail>("/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  uploadFile: (formData: FormData) =>
    request<AnalysisDetail>("/analyze/upload", {
      method: "POST",
      body: formData,
    }),

  uploadProject: (formData: FormData) =>
    request<AnalysisDetail | { job_id: string; status: string; analysis_id: number | null; error?: string }>(
      "/analyze/project",
      {
        method: "POST",
        body: formData,
      }
    ),

  getJobStatus: (jobId: string) =>
    request<{ job_id: string; status: string; analysis_id: number | null; error?: string }>(
      `/analyze/jobs/${jobId}`
    ),

  analyzeGitRepo: (payload: {
    repo_url: string;
    branch?: string;
    analysis_type?: string;
    include_ai?: boolean;
    store_source_code?: boolean;
  }) =>
    request<any>("/analyze/git", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listGitIngestions: () => request<any[]>("/analyze/git/history"),

  resolveIssue: (issueId: number, isResolved: boolean) =>
    request<Issue>(`/bugs/issues/${issueId}/resolve`, {
      method: "PATCH",
      body: JSON.stringify({ is_resolved: isResolved }),
    }),

  explainCode: (payload: {
    code: string;
    language: string;
    question: string;
    selected_block?: string;
    include_bengali?: boolean;
  }) =>
    request<ExplainResponse>("/ai/explain", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  fixCode: (payload: {
    code: string;
    language: string;
    filename: string;
    issue_title?: string;
    issue_description?: string;
    line_number?: number;
    analysis_id?: number;
  }) =>
    request<FixResponse>("/ai/fix", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  optimizeCode: (payload: { code: string; language: string; filename: string }) =>
    request<{
      original_code: string;
      optimized_code: string;
      explanation: string;
      complexity_before: string;
      complexity_after: string;
      validation: FixResponse["validation"];
    }>("/ai/optimize", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  securityScan: (payload: { code: string; language: string; filename: string }) =>
    request<SecurityScanResponse>("/security/scan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  performanceAnalyze: (payload: { code: string; language: string; filename: string }) =>
    request<PerformanceResponse>("/performance/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateTests: (payload: {
    code: string;
    language: string;
    filename: string;
    target_function?: string;
  }) =>
    request<TestGenerateResponse>("/tests/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listHistory: (params?: { search?: string; language?: string; severity?: string }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.language && params.language !== "all") qs.set("language", params.language);
    if (params?.severity && params.severity !== "all") qs.set("severity", params.severity);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ total: number; items: HistoryItem[] }>(`/history${suffix}`);
  },

  getAnalysis: (id: number) => request<AnalysisDetail>(`/history/${id}`),

  deleteHistoryItem: (id: number) =>
    request<{ message: string }>(`/history/${id}`, { method: "DELETE" }),

  clearHistory: () =>
    request<{ message: string; deleted_count: number }>("/history", { method: "DELETE" }),

  getReport: (id: number) => request<Record<string, any>>(`/reports/${id}`),

  downloadReport: async (id: number, format: "pdf" | "json") => {
    const token = getStoredToken();
    const resp = await fetch(`${API_BASE}/reports/${id}/download?format=${format}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) {
      let detail = `Failed to download ${format.toUpperCase()} report (${resp.status})`;
      try {
        const err = await resp.json();
        if (err?.detail) detail = String(err.detail);
      } catch {
        // ignore non-json body
      }
      throw new ApiError(detail, resp.status);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `doom-sentinel-ai-report-${id}.${format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },

  // Patch generation & verification
  listPatches: (analysisId?: number) => {
    const qs = analysisId ? `?analysis_id=${analysisId}` : "";
    return request<any[]>(`/patches/${qs}`);
  },

  getPatch: (patchId: number) => request<any>(`/patches/${patchId}`),

  approvePatch: (patchId: number, approve: boolean) =>
    request<any>("/patches/approve", {
      method: "POST",
      body: JSON.stringify({ patch_id: patchId, approve }),
    }),

  applyPatch: (patchId: number) =>
    request<any>("/patches/apply", {
      method: "POST",
      body: JSON.stringify({ patch_id: patchId }),
    }),

  rollbackPatch: (patchId: number) =>
    request<any>("/patches/rollback", {
      method: "POST",
      body: JSON.stringify({ patch_id: patchId }),
    }),

  regeneratePatch: (patchId: number, feedback?: string) =>
    request<any>("/patches/regenerate", {
      method: "POST",
      body: JSON.stringify({ patch_id: patchId, feedback }),
    }),

  verifyPatch: (patchId: number) =>
    request<any>("/patches/verify", {
      method: "POST",
      body: JSON.stringify({ patch_id: patchId }),
    }),

  listVerifications: (patchId?: number) => {
    const qs = patchId ? `?patch_id=${patchId}` : "";
    return request<any[]>(`/patches/verifications${qs}`);
  },

  generatePatch: (payload: {
    analysis_id: number;
    file_path: string;
    issue_title?: string;
    issue_description?: string;
    line_number?: number;
    preferred_provider?: string;
    store_source_code?: boolean;
  }) => request<any>("/patches/generate", { method: "POST", body: JSON.stringify(payload) }),

  // Agent workflow & Patch Sets
  getSandboxStatus: () => request<any>("/patches/sandbox/status"),

  listPatchSets: (analysisId?: number) => {
    const qs = analysisId ? `?analysis_id=${analysisId}` : "";
    return request<any[]>(`/patches/sets${qs}`);
  },

  getPatchSet: (patchSetId: number) => request<any>(`/patches/sets/${patchSetId}`),

  generatePatchSet: (payload: {
    analysis_id: number;
    title?: string;
    issue_description?: string;
    target_files?: string[];
    preferred_provider?: string;
  }) =>
    request<any>("/patches/sets/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  verifyPatchSet: (patchSetId: number) =>
    request<any>("/patches/sets/verify", {
      method: "POST",
      body: JSON.stringify({ patch_set_id: patchSetId }),
    }),

  approvePatchSet: (patchSetId: number, approve: boolean) =>
    request<any>("/patches/sets/approve", {
      method: "POST",
      body: JSON.stringify({ patch_set_id: patchSetId, approve }),
    }),

  applyPatchSet: (patchSetId: number) =>
    request<any>("/patches/sets/apply", {
      method: "POST",
      body: JSON.stringify({ patch_set_id: patchSetId }),
    }),

  rollbackPatchSet: (patchSetId: number) =>
    request<any>("/patches/sets/rollback", {
      method: "POST",
      body: JSON.stringify({ patch_set_id: patchSetId }),
    }),

  runAgentWorkflow: (payload: {
    project_name: string;
    analysis_id?: number;
    files?: { file_path: string; code: string; language?: string }[];
    analysis_type?: string;
    include_ai?: boolean;
    preferred_provider?: string;
    store_source_code?: boolean;
    async_mode?: boolean;
  }) =>
    request<any>("/patches/agent/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listAgentExecutions: () => request<any[]>("/patches/agent/history"),

  getAgentExecution: (executionId: number) =>
    request<any>(`/patches/agent/history/${executionId}`),

  cancelAgentExecution: (executionId: number) =>
    request<any>("/patches/agent/cancel", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId }),
    }),
};
