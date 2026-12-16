import React, { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Cpu } from "lucide-react";
import { Badge, Button, Card, CardHeader, ErrorBanner, Input, Select } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [storeSourceCode, setStoreSourceCode] = useState(user?.store_source_code ?? false);
  const [aiProvider, setAiProvider] = useState(user?.preferred_ai_provider || "auto");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setFullName(user?.full_name || "");
    setStoreSourceCode(user?.store_source_code ?? false);
    setAiProvider(user?.preferred_ai_provider || "auto");
  }, [user?.full_name, user?.store_source_code, user?.preferred_ai_provider]);

  const { data: caps } = useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api.capabilities(),
  });

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      await api.updateProfile({
        full_name: fullName,
        store_source_code: storeSourceCode,
        preferred_ai_provider: aiProvider,
      });
      await refreshUser();
      setSavedMsg("Settings saved successfully.");
    } catch (err: any) {
      setError(err?.message || "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-50">Profile, Privacy & Analyzer Capabilities</h1>
        <p className="text-xs text-slate-400">
          API keys are managed exclusively on the backend server and never exposed in browser code.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="User Preferences & Privacy Controls" />
          <form onSubmit={handleSave} className="space-y-4 p-5">
            <ErrorBanner message={error} />
            {savedMsg && (
              <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                <CheckCircle2 className="h-4 w-4" /> {savedMsg}
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs text-slate-400">Username</label>
              <Input disabled value={user?.username || ""} />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Full Name</label>
              <Input value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-400">
                Preferred AI Provider Adapter
              </label>
              <Select
                className="w-full"
                value={aiProvider}
                onChange={(e) => setAiProvider(e.target.value)}
              >
                <option value="auto">Auto (Use first configured server provider or offline)</option>
                <option value="gemini">Google Gemini</option>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic Claude</option>
                <option value="ollama">Ollama Local Model</option>
                <option value="offline">Offline Deterministic Mode Only</option>
              </Select>
            </div>

            <label className="flex items-start gap-2.5 rounded-lg border border-border bg-canvas/70 p-3 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={storeSourceCode}
                onChange={(e) => setStoreSourceCode(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                Store analyzed source code in History database (when off, only SHA-256 fingerprint
                and issue diagnostics are stored).
              </span>
            </label>

            <Button type="submit" disabled={saving}>
              {saving ? "Saving..." : "Save Settings"}
            </Button>
          </form>
        </Card>

        <Card>
          <CardHeader
            title="Backend Engine & Compiler Status"
            subtitle="Live detection of installed compilers, linters, and AI provider configuration"
          />
          <div className="space-y-3 p-5 text-xs">
            <div className="flex items-center justify-between rounded-lg border border-border bg-canvas px-4 py-3">
              <span className="flex items-center gap-2 font-medium text-slate-200">
                <Cpu className="h-4 w-4 text-accentCyan" /> Server AI Adapter
              </span>
              <Badge
                className={
                  caps?.ai_provider_configured
                    ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
                    : "border-amber-500/30 bg-amber-500/15 text-amber-300"
                }
              >
                {caps?.ai_provider_configured
                  ? `Active: ${caps.ai_provider_active}`
                  : "Offline Static + ML Mode"}
              </Badge>
            </div>

            {caps?.languages.map((lang) => (
              <div
                key={lang.language}
                className="rounded-lg border border-border bg-canvas/70 p-3 space-y-1"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold uppercase text-slate-100">{lang.language}</span>
                  <Badge className="text-accentCyan">{lang.support_level}</Badge>
                </div>
                <p className="text-slate-400">{lang.notes}</p>
                <div className="flex flex-wrap gap-1 pt-1">
                  {lang.available_tools.map((tool) => (
                    <Badge key={tool}>{tool}</Badge>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
