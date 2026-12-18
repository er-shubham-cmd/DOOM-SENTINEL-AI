import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { LoginCinematicBackground } from "@/components/LoginCinematicBackground";
import { Button, Card, Input } from "@/components/ui/Primitives";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

type AuthMode = "login" | "register" | "reset";

export function AuthPage() {
  const [searchParams] = useSearchParams();
  const initialMode = (searchParams.get("mode") as AuthMode) || "login";
  const [mode, setMode] = useState<AuthMode>(
    ["login", "register", "reset"].includes(initialMode) ? initialMode : "login"
  );

  useEffect(() => {
    const paramMode = searchParams.get("mode") as AuthMode | null;
    if (paramMode && ["login", "register", "reset"].includes(paramMode)) {
      setMode(paramMode);
    }
  }, [searchParams]);
  const { login, register } = useAuth();
  const navigate = useNavigate();

  // Login / Register state
  const [identifier, setIdentifier] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [storeSourceCode, setStoreSourceCode] = useState(false);

  // Reset state
  const [resetEmail, setResetEmail] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [resetStage, setResetStage] = useState<"request" | "confirm">("request");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(identifier, password);
        navigate("/dashboard");
      } else if (mode === "register") {
        await register({
          username,
          email,
          password,
          full_name: fullName || undefined,
          store_source_code: storeSourceCode,
        });
        navigate("/dashboard");
      } else if (mode === "reset" && resetStage === "request") {
        const res = await api.requestPasswordReset(resetEmail);
        setInfo(
          res.reset_token_preview
            ? `${res.message} Dev token: ${res.reset_token_preview}`
            : res.message
        );
        if (res.reset_token_preview) {
          setResetToken(res.reset_token_preview);
        }
        setResetStage("confirm");
      } else if (mode === "reset" && resetStage === "confirm") {
        const res = await api.confirmPasswordReset(resetToken, newPassword);
        setInfo(res.message);
        setMode("login");
        setResetStage("request");
      }
    } catch (err: any) {
      setError(err?.message || "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center overflow-x-hidden bg-[#04070d] px-4 py-12">
      <LoginCinematicBackground />

      <Link to="/" className="relative z-10 mb-8 flex items-center gap-2.5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-accentBlue/30 bg-accentBlue/15 text-accentCyan">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <span className="text-lg font-bold tracking-tight text-slate-50">DOOM SENTINEL AI</span>
      </Link>

      <Card className="relative z-10 w-full max-w-md border-white/15 bg-surface/80 p-6 shadow-2xl backdrop-blur-md">
        <div className="mb-6 flex rounded-lg border border-border bg-canvas p-1 text-xs font-medium">
          {(["login", "register", "reset"] as AuthMode[]).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => {
                setMode(tab);
                setError(null);
                setInfo(null);
              }}
              className={`flex-1 rounded-md py-2 capitalize transition-colors ${
                mode === tab
                  ? "bg-accentBlue text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab === "reset" ? "Reset Password" : tab === "login" ? "Sign In" : "Register"}
            </button>
          ))}
        </div>

        {error && (
          <div className="mb-4 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
            {error}
          </div>
        )}
        {info && (
          <div className="mb-4 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300 break-all">
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "login" && (
            <>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Username or Email
                </label>
                <Input
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="developer@example.com"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Password</label>
                <Input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </div>
            </>
          )}

          {mode === "register" && (
            <>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Username</label>
                <Input
                  required
                  minLength={3}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="dev_guardian"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Email</label>
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="dev@example.com"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Full Name (optional)
                </label>
                <Input
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Ada Lovelace"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  Password (min 8 characters)
                </label>
                <Input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                />
              </div>
              <label className="flex items-start gap-2.5 rounded-lg border border-border bg-canvas/70 p-3 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={storeSourceCode}
                  onChange={(e) => setStoreSourceCode(e.target.checked)}
                  className="mt-0.5 rounded border-border"
                />
                <span>
                  Allow saving my analyzed source code in history (disabled by default for privacy).
                </span>
              </label>
            </>
          )}

          {mode === "reset" && resetStage === "request" && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Registered Email
              </label>
              <Input
                type="email"
                required
                value={resetEmail}
                onChange={(e) => setResetEmail(e.target.value)}
                placeholder="dev@example.com"
              />
            </div>
          )}

          {mode === "reset" && resetStage === "confirm" && (
            <>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">Reset Token</label>
                <Input
                  required
                  value={resetToken}
                  onChange={(e) => setResetToken(e.target.value)}
                  placeholder="Paste reset token"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-300">
                  New Password (min 8 chars)
                </label>
                <Input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </div>
            </>
          )}

          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting
              ? "Processing..."
              : mode === "login"
              ? "Sign In"
              : mode === "register"
              ? "Create Account"
              : resetStage === "request"
              ? "Request Reset Token"
              : "Confirm New Password"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
