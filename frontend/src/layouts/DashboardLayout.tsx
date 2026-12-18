import React, { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  Bug,
  Code2,
  FileText,
  FlaskConical,
  GitCompare,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Wand2,
  X,
} from "lucide-react";
import { AuthenticatedBackground } from "@/components/AuthenticatedBackground";
import { useAuth } from "@/hooks/useAuth";
import { cn } from "@/utils/cn";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/dashboard/analyzer", label: "Repository Analyzer", icon: Code2 },
  { to: "/dashboard/bugs", label: "Bug Detection", icon: Bug },
  { to: "/dashboard/security", label: "Security Scanner", icon: ShieldAlert },
  { to: "/dashboard/performance", label: "Performance Analyzer", icon: Activity },
  { to: "/dashboard/fixer", label: "AI Patch Generator", icon: Wand2 },
  { to: "/dashboard/tests", label: "Test Runner", icon: FlaskConical },
  { to: "/dashboard/compare", label: "Patch Comparison", icon: GitCompare },
  { to: "/dashboard/history", label: "Analysis History", icon: History },
  { to: "/dashboard/patch-review", label: "Patch Review", icon: ShieldCheck },
  { to: "/dashboard/verification-report", label: "Verification Report", icon: FileText },
  { to: "/dashboard/agent-history", label: "Agent History", icon: GitCompare },
  { to: "/dashboard/reports", label: "Reports", icon: FileText },
  { to: "/dashboard/settings", label: "Settings", icon: Settings },
];

export function DashboardLayout() {
  const { user, logout, workspace } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate("/");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col border-r border-cyan-500/20 bg-surface/75 backdrop-blur-md">
      <div className="flex items-center justify-between border-b border-border px-4 py-4">
        <NavLink to="/" className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-accentBlue/15 border border-accentBlue/30 text-accentCyan">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold tracking-tight text-slate-100">DOOM SENTINEL AI</p>
            <p className="text-[10px] text-slate-400">Autonomous Audit • Verified Patches</p>
          </div>
        </NavLink>
        <button
          className="rounded-md p-1 text-slate-400 hover:text-slate-100 lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-label="Close sidebar"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  isActive
                    ? "bg-accentBlue/15 text-accentCyan border border-accentBlue/30"
                    : "text-slate-400 hover:bg-panel hover:text-slate-100 border border-transparent"
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-border p-3 space-y-2">
        <div className="rounded-lg border border-border bg-panel/70 px-3 py-2">
          <p className="text-xs font-medium text-slate-200 truncate">{user?.username}</p>
          <p className="text-[11px] text-slate-400 truncate">{user?.email}</p>
        </div>
        <button
          onClick={handleLogout}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-slate-400 hover:bg-red-500/10 hover:text-red-300 transition-colors"
        >
          <LogOut className="h-4 w-4" />
          Sign Out
        </button>
      </div>
    </div>
  );

  return (
    <div className="auth-shell-stage relative flex min-h-screen w-full max-w-full overflow-x-hidden bg-[#040814] text-slate-100">
      <AuthenticatedBackground />

      <aside className="relative z-10 hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64">{sidebarContent}</div>
          <div className="flex-1 bg-black/60" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between gap-2 border-b border-cyan-500/20 bg-surface/65 backdrop-blur-md px-4 lg:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              className="shrink-0 rounded-md p-1.5 text-slate-300 hover:bg-panel lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="truncate text-xs text-slate-400">
              Active File:{" "}
              <span className="font-mono text-slate-200">{workspace.filename}</span>
            </span>
          </div>
          <div className="flex shrink-0 items-center gap-3 text-xs">
            {workspace.activeAnalysis && (
              <span className="whitespace-nowrap rounded-md border border-border bg-panel px-2.5 py-1 text-slate-300">
                Analysis #{workspace.activeAnalysis.id} •{" "}
                <span className="text-accentCyan font-medium">
                  {workspace.activeAnalysis.total_issues} issues
                </span>
              </span>
            )}
          </div>
        </header>

        <main className="min-w-0 flex-1 overflow-x-hidden overflow-y-auto p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
