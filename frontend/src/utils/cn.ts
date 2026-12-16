import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function severityColor(severity: string): string {
  switch (severity) {
    case "Critical":
      return "bg-red-500/15 text-red-400 border-red-500/30";
    case "High":
      return "bg-orange-500/15 text-orange-400 border-orange-500/30";
    case "Medium":
      return "bg-amber-500/15 text-amber-300 border-amber-500/30";
    case "Low":
      return "bg-sky-500/15 text-sky-300 border-sky-500/30";
    default:
      return "bg-slate-500/15 text-slate-300 border-slate-500/30";
  }
}

export function sourceLabel(source: string): string {
  switch (source) {
    case "compiler_diagnostic":
      return "Compiler Diagnostic";
    case "static_analyzer":
      return "Confirmed Static Analyzer";
    case "pattern_detector":
      return "Pattern Detector";
    case "ml_classifier":
      return "ML Classifier";
    case "ai_suspicion":
      return "AI Suspicion (Contextual)";
    default:
      return "Unverified Recommendation";
  }
}
