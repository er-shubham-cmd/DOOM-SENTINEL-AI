export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string | null;
  store_source_code: boolean;
  preferred_ai_provider: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Issue {
  id: number;
  analysis_id: number;
  file_path: string;
  category: string;
  severity: "Critical" | "High" | "Medium" | "Low" | "Informational" | string;
  title: string;
  description: string;
  why_it_matters: string;
  line_number: number;
  end_line_number: number | null;
  code_snippet: string;
  confidence: number;
  detection_source: string;
  rule_id: string | null;
  suggested_fix: string | null;
  is_resolved: boolean;
  created_at: string;
}

export interface CodeVersion {
  id: number;
  file_path: string;
  original_code_reference: string;
  original_code_stored: string | null;
  suggested_code: string | null;
  validation_status: string | null;
  validation_summary: string | null;
  created_at: string;
}

export interface AnalysisDetail {
  id: number;
  project_name: string;
  filename: string;
  language: string;
  analysis_type: string;
  total_issues: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  info_count: number;
  resolved_count: number;
  quality_score: number;
  ml_risk_score: number | null;
  lines_analyzed: number;
  files_count: number;
  status: string;
  created_at: string;
  issues: Issue[];
  code_versions: CodeVersion[];
  summary: Record<string, any>;
}

export interface DashboardStats {
  total_analyses: number;
  total_detected_issues: number;
  critical_issues: number;
  resolved_issues: number;
  average_quality_score: number;
  severity_distribution: { severity: string; count: number }[];
  language_distribution: { language: string; count: number; avg_quality_score: number }[];
  quality_trend: {
    date: string;
    avg_quality_score: number;
    analyses_count: number;
    issues_count: number;
  }[];
  recent_analyses: {
    analysis_id: number;
    filename: string;
    project_name: string;
    language: string;
    total_issues: number;
    critical_count: number;
    quality_score: number;
    status: string;
    created_at: string;
  }[];
}

export interface ExplainResponse {
  language: string;
  question: string;
  provider_used: string;
  is_ai_generated: boolean;
  simple_english: string;
  detailed_technical: string;
  bengali_explanation: string | null;
  edge_cases: string[];
  efficiency_notes: string;
  improvement_tips: string[];
}

export interface FixValidationResult {
  passed: boolean;
  previous_issue_count: number;
  new_issue_count: number;
  resolved_issues: number;
  remaining_issues: number;
  syntax_valid: boolean;
  checks_run: string[];
  summary: string;
}

export interface FixResponse {
  language: string;
  provider_used: string;
  is_ai_generated: boolean;
  original_code: string;
  suggested_code: string;
  changed_lines: number[];
  total_changed_lines: number;
  explanation: string;
  expected_improvement: string;
  validation: FixValidationResult;
}

export interface SecurityFinding {
  category: string;
  severity: string;
  line_number: number;
  title: string;
  description: string;
  potential_impact: string;
  recommended_practice: string;
  detection_source: string;
  confidence: number;
  code_snippet: string;
  cwe_id: string | null;
}

export interface SecurityScanResponse {
  language: string;
  filename: string;
  tools_used: string[];
  total_findings: number;
  risk_level: string;
  findings: SecurityFinding[];
}

export interface PerformanceResponse {
  language: string;
  filename: string;
  complexity: {
    estimated_time_complexity: string;
    estimated_space_complexity: string;
    max_loop_nesting: number;
    cyclomatic_complexity: number;
    analysis_basis: string;
  };
  findings: {
    title: string;
    severity: string;
    line_number: number;
    description: string;
    estimated_time_complexity: string;
    estimated_space_complexity: string;
    suggested_optimization: string;
    trade_offs: string;
    detection_source: string;
    code_snippet: string;
  }[];
  benchmark_executed: boolean;
  benchmark_note: string;
  benchmark_points: { input_size: number; original_ms: number; optimized_ms: number | null }[];
}

export interface TestGenerateResponse {
  language: string;
  framework: string;
  provider_used: string;
  is_ai_generated: boolean;
  test_filename: string;
  test_code: string;
  cases: {
    name: string;
    category: string;
    description: string;
    input_values: string;
    expected_output: string;
  }[];
  sandbox_note: string;
  summary: Record<string, any>;
}

export interface HistoryItem {
  id: number;
  project_name: string;
  filename: string;
  language: string;
  analysis_type: string;
  total_issues: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  info_count: number;
  resolved_count: number;
  quality_score: number;
  ml_risk_score: number | null;
  lines_analyzed: number;
  files_count: number;
  status: string;
  source_stored: boolean;
  created_at: string;
}

export interface CapabilitiesResponse {
  ai_provider_active: string;
  ai_provider_configured: boolean;
  supported_providers: string[];
  languages: {
    language: string;
    extensions: string[];
    static_tools: string[];
    available_tools: string[];
    compiler_available: boolean;
    support_level: string;
    notes: string;
  }[];
  max_file_size_bytes: number;
  max_zip_size_bytes: number;
  max_project_files: number;
}

export interface Patch {
  patch_id: number;
  file_path: string;
  title: string;
  description: string;
  status: string;
  is_approved: boolean;
  is_applied: boolean;
  is_ai_generated: boolean;
  provider_used: string;
  created_at: string;
}

export interface PatchDetail {
  patch_id: number;
  file_path: string;
  title: string;
  description: string;
  original_code: string;
  suggested_code: string;
  diff_patch: string | null;
  changed_lines: number[];
  explanation: string | null;
  expected_improvement: string | null;
  provider_used: string;
  is_ai_generated: boolean;
  status: string;
  is_approved: boolean;
  is_applied: boolean;
  created_at: string;
}

export interface Verification {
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

export interface AgentExecution {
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
