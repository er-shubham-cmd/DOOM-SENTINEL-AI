import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/hooks/useAuth";

export function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading, sessionError, refreshUser, logout } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-slate-300">
        <div className="flex items-center gap-3 rounded-xl border border-border bg-surface px-6 py-4 text-sm">
          <span className="h-3 w-3 animate-ping rounded-full bg-accentCyan" />
          Loading DOOM SENTINEL AI workspace...
        </div>
      </div>
    );
  }

  if (!user && sessionError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4 text-slate-200">
        <div className="max-w-md space-y-4 rounded-xl border border-border bg-surface p-6 text-center text-xs">
          <p className="text-sm font-semibold text-slate-100">Connecting to Analysis Backend</p>
          <p className="text-slate-400">{sessionError}</p>
          <div className="flex justify-center gap-2">
            <button
              type="button"
              onClick={() => void refreshUser()}
              className="rounded-lg bg-accentBlue px-4 py-2 font-medium text-white hover:bg-blue-500"
            >
              Retry Connection
            </button>
            <button
              type="button"
              onClick={() => void logout()}
              className="rounded-lg border border-border px-4 py-2 text-slate-300 hover:bg-panel"
            >
              Sign In Again
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/auth" state={{ from: location }} replace />;
  }

  return <>{children}</>;
}
