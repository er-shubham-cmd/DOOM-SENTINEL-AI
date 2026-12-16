import React, { useState } from "react";
import { Download, FlaskConical } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Input } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import type { TestGenerateResponse } from "@/types";

export function TestGeneratorPage() {
  const { workspace } = useAuth();
  const [targetFunction, setTargetFunction] = useState("");
  const [res, setRes] = useState<TestGenerateResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.generateTests({
        code: workspace.code,
        language: workspace.language,
        filename: workspace.filename,
        target_function: targetFunction || undefined,
      });
      setRes(data);
    } catch (err: any) {
      setError(err?.message || "Test generation failed");
    } finally {
      setLoading(false);
    }
  };

  const downloadTestFile = () => {
    if (!res) return;
    const blob = new Blob([res.test_code], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = res.test_filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Automated Test Case Generator</h1>
          <p className="text-xs text-slate-400">
            Generates Normal, Boundary, Edge, Empty, Invalid, and Exception Handling test cases.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Input
            className="w-56"
            value={targetFunction}
            onChange={(e) => setTargetFunction(e.target.value)}
            placeholder="Target function (optional)"
          />
          <Button onClick={generate} disabled={loading}>
            <FlaskConical className="h-4 w-4" /> {loading ? "Generating..." : "Generate Tests"}
          </Button>
        </div>
      </div>

      <ErrorBanner message={error} />

      {res && (
        <div className="space-y-5">
          <div className="rounded-xl border border-border bg-panel/70 px-4 py-3 text-xs text-slate-300 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge className="text-accentCyan">{res.framework}</Badge>
              <Badge>{res.provider_used}</Badge>
              <span>{res.sandbox_note}</span>
            </div>
            <Button size="sm" variant="secondary" onClick={downloadTestFile}>
              <Download className="h-3.5 w-3.5" /> Download {res.test_filename}
            </Button>
          </div>

          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {res.cases.map((tc, i) => (
              <Card key={i} className="p-4 space-y-1.5 text-xs">
                <Badge className="border-accentViolet/30 bg-accentViolet/15 text-violet-300">
                  {tc.category}
                </Badge>
                <p className="font-mono font-semibold text-slate-100">{tc.name}</p>
                <p className="text-slate-400">{tc.description}</p>
                <p className="text-slate-300">
                  <strong>Inputs:</strong> <span className="font-mono">{tc.input_values}</span>
                </p>
                <p className="text-emerald-300/90">
                  <strong>Expected:</strong> {tc.expected_output}
                </p>
              </Card>
            ))}
          </div>

          <Card className="overflow-hidden">
            <div className="border-b border-border bg-panel/70 px-4 py-2 font-mono text-xs text-slate-200">
              {res.test_filename}
            </div>
            <pre className="max-h-[420px] overflow-auto bg-canvas p-4 font-mono text-xs text-slate-200">
              {res.test_code}
            </pre>
          </Card>
        </div>
      )}
    </div>
  );
}
