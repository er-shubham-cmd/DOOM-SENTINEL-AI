import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "@/hooks/useAuth";
import { LandingPage } from "@/pages/LandingPage";
import { AuthPage } from "@/pages/AuthPage";
import { DashboardLayout } from "@/layouts/DashboardLayout";
import { AuthenticatedBackground } from "@/components/AuthenticatedBackground";
import {
  LoginCinematicBackground,
  computeLoginCinematicState,
} from "@/components/LoginCinematicBackground";
import { AnalyzerPage } from "@/pages/AnalyzerPage";
import { AgentHistoryPage } from "@/pages/AgentHistoryPage";
import { PatchReviewPage } from "@/pages/PatchReviewPage";
import { VerificationReportPage } from "@/pages/VerificationReportPage";
import { FileUploadZone } from "@/components/FileUploadZone";
import { LANGUAGE_META } from "@/utils/examples";

function renderWithProviders(ui: React.ReactElement, initialRoute = "/") {
  const qc = new QueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe("DOOM SENTINEL AI Frontend", () => {
  it("renders landing page hero, preview toggle, and feature cards", () => {
    renderWithProviders(<LandingPage />);
    expect(screen.getByText("Autonomous Repository Audit & Verified Patches")).toBeInTheDocument();
    expect(screen.getByText("Autonomous Bug Auditor")).toBeInTheDocument();
    expect(screen.getByText("Automated Test Runner")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Validated Fix"));
    expect(
      screen.getByText(/Post-fix static validation passed/i)
    ).toBeInTheDocument();
  });

  it("switches authentication tabs between sign in, register, and password reset", () => {
    renderWithProviders(<AuthPage />, "/auth");
    expect(screen.getByPlaceholderText("developer@example.com")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Register"));
    expect(screen.getByPlaceholderText("dev_guardian")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Reset Password"));
    expect(screen.getByText("Request Reset Token")).toBeInTheDocument();
  });

  it("rejects unsupported file extensions in FileUploadZone", async () => {
    const onFiles = vi.fn();
    const onZip = vi.fn();
    const onClear = vi.fn();
    const { container } = render(
      <FileUploadZone
        selectedFiles={[]}
        zipArchive={null}
        onFilesSelected={onFiles}
        onZipSelected={onZip}
        onClearAll={onClear}
      />
    );
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const badFile = new File(["binary"], "payload.exe", { type: "application/octet-stream" });
    fireEvent.change(input, { target: { files: [badFile] } });

    expect(await screen.findByText(/Unsupported file 'payload.exe'/i)).toBeInTheDocument();
    expect(onFiles).not.toHaveBeenCalled();
  });

  it("exposes all 8 supported languages in LANGUAGE_META", () => {
    expect(Object.keys(LANGUAGE_META)).toEqual([
      "python",
      "javascript",
      "typescript",
      "java",
      "cpp",
      "c",
      "go",
      "php",
    ]);
  });

  it("renders GitHub Repo URL tab and Run Autonomous Agent button in AnalyzerPage", () => {
    renderWithProviders(<AnalyzerPage />, "/dashboard/analyzer");
    expect(screen.getByText("Run Autonomous Agent")).toBeInTheDocument();
    fireEvent.click(screen.getByText("GitHub Repo URL"));
    expect(screen.getByPlaceholderText("https://github.com/owner/repository")).toBeInTheDocument();
  });

  it("renders PatchReviewPage without stalling when analysisId param is omitted", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [],
      })
    );
    renderWithProviders(<PatchReviewPage />, "/dashboard/patch-review");
    expect(await screen.findByText("Patch Review & Approval")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Single-File Patches/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Multi-File Patch Sets/i })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("renders VerificationReportPage with coordinated PatchSet verifications", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/patches/sets")) {
          return Promise.resolve({
            ok: true,
            json: async () => [
              {
                patch_set_id: 7,
                title: "Coordinated Fix Set",
                verification_status: "VERIFIED",
                status: "approved",
                affected_files: ["a.py", "b.py"],
                verification_summary: "Files in set: 2 | Regression=False",
              },
            ],
          });
        }
        return Promise.resolve({ ok: true, json: async () => [] });
      })
    );
    renderWithProviders(<VerificationReportPage />, "/dashboard/verification-report");
    expect(await screen.findByText("Coordinated Multi-File Patch Set Verifications")).toBeInTheDocument();
    expect(screen.getByText("Coordinated Fix Set")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("renders AgentHistoryPage with repository selector and Run Autonomous Agent button", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/patches/agent/history")) {
          return Promise.resolve({ ok: true, json: async () => [] });
        }
        if (url.includes("/history")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              total: 1,
              items: [{ id: 12, project_name: "Demo Repo", files_count: 3, total_issues: 2 }],
            }),
          });
        }
        if (url.includes("/patches/sandbox/status")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              isolation_mode: "subprocess_tempdir",
              env_isolation: "strict_allowlist",
              timeout_seconds: 15,
              limitations: ["No Docker on host"],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: async () => [] });
      })
    );
    renderWithProviders(<AgentHistoryPage />, "/dashboard/agent-history");
    expect(await screen.findByText("Autonomous Agent Console & History")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run Autonomous Agent/i })).toBeInTheDocument();
    expect(screen.getByText(/subprocess_tempdir/i)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("mounts unified 3D authenticated background in DashboardLayout and excludes Login, Registration, and Landing", () => {
    const authView = renderWithProviders(<AuthPage />, "/auth");
    expect(screen.queryByTestId("authenticated-3d-background")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("Register"));
    expect(screen.queryByTestId("authenticated-3d-background")).not.toBeInTheDocument();
    authView.unmount();

    const landingView = renderWithProviders(<LandingPage />, "/");
    expect(screen.queryByTestId("authenticated-3d-background")).not.toBeInTheDocument();
    landingView.unmount();

    const dashView = renderWithProviders(<DashboardLayout />, "/dashboard");
    const bg = screen.getByTestId("authenticated-3d-background");
    expect(bg).toBeInTheDocument();
    expect(bg).toHaveAttribute("data-engine", "three-webgl");
    expect(bg).toHaveAttribute(
      "data-ai-assets",
      "ai-sentinel-shield-core,ai-sentinel-cosmos-backdrop"
    );
    expect(screen.getByTestId("sentinel-3d-canvas")).toBeInTheDocument();
    const img = bg.querySelector('img[data-bg-asset="auth-shield"]') as HTMLImageElement | null;
    expect(img).not.toBeNull();
    expect(img?.getAttribute("src")).toBeTruthy();
    dashView.unmount();
  });

  it("respects prefers-reduced-motion in AuthenticatedBackground", () => {
    const origMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)",
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    render(<AuthenticatedBackground />);
    const bg = screen.getByTestId("authenticated-3d-background");
    expect(bg).toHaveAttribute("data-reduced-motion", "true");
    expect(bg).toHaveAttribute("data-webgl-active", "false");
    window.matchMedia = origMatchMedia;
  });

  it("mounts single persistent LoginCinematicBackground across Sign In, Register, and Reset Password only", () => {
    const authView = renderWithProviders(<AuthPage />, "/auth");
    const initialBg = screen.getByTestId("login-cinematic-background");
    expect(initialBg).toBeInTheDocument();
    expect(initialBg).toHaveAttribute("data-characters", "doctor-doom,iron-man");
    expect(initialBg).toHaveAttribute("data-scene-phase", "doom");
    expect(screen.getAllByTestId("login-cinematic-background")).toHaveLength(1);
    expect(screen.getByTestId("login-3d-canvas")).toBeInTheDocument();
    expect(screen.queryByTestId("authenticated-3d-background")).not.toBeInTheDocument();

    // Switching to Register keeps the exact same single background instance
    fireEvent.click(screen.getByText("Register"));
    expect(screen.getAllByTestId("login-cinematic-background")).toHaveLength(1);
    expect(screen.getByTestId("login-cinematic-background")).toBe(initialBg);

    // Switching to Reset Password keeps the exact same single background instance
    fireEvent.click(screen.getByText("Reset Password"));
    expect(screen.getAllByTestId("login-cinematic-background")).toHaveLength(1);
    expect(screen.getByTestId("login-cinematic-background")).toBe(initialBg);

    // Switching back to Sign In keeps it persistent without duplication
    fireEvent.click(screen.getByText("Sign In"));
    expect(screen.getAllByTestId("login-cinematic-background")).toHaveLength(1);
    expect(screen.getByTestId("login-cinematic-background")).toBe(initialBg);
    authView.unmount();

    // Direct /auth?mode=register and /auth?mode=reset show LoginCinematicBackground
    const regDirect = renderWithProviders(<AuthPage />, "/auth?mode=register");
    expect(screen.getAllByTestId("login-cinematic-background")).toHaveLength(1);
    regDirect.unmount();

    const resetDirect = renderWithProviders(<AuthPage />, "/auth?mode=reset");
    expect(screen.getAllByTestId("login-cinematic-background")).toHaveLength(1);
    resetDirect.unmount();

    // Landing and Dashboard strictly exclude LoginCinematicBackground
    const landingView = renderWithProviders(<LandingPage />, "/");
    expect(screen.queryByTestId("login-cinematic-background")).not.toBeInTheDocument();
    landingView.unmount();

    const dashView = renderWithProviders(<DashboardLayout />, "/dashboard");
    expect(screen.queryByTestId("login-cinematic-background")).not.toBeInTheDocument();
    expect(screen.getByTestId("authenticated-3d-background")).toBeInTheDocument();
    dashView.unmount();
  });

  it("computes smooth repeating Doctor Doom -> Iron Man blur crossfade timeline", () => {
    const start = computeLoginCinematicState(1.5);
    expect(start.phase).toBe("doom");
    expect(start.doomWeight).toBe(1);
    expect(start.ironWeight).toBe(0);
    expect(start.doomBlur).toBe(0);

    const midToIron = computeLoginCinematicState(6.3);
    expect(midToIron.phase).toBe("transition-to-ironman");
    expect(midToIron.doomBlur).toBeGreaterThan(0.2);
    expect(midToIron.doomWeight).toBeGreaterThan(0);
    expect(midToIron.ironWeight).toBeGreaterThan(0);

    const iron = computeLoginCinematicState(9.5);
    expect(iron.phase).toBe("ironman");
    expect(iron.ironWeight).toBe(1);
    expect(iron.doomWeight).toBe(0);
    expect(iron.ironBlur).toBe(0);

    const midToDoom = computeLoginCinematicState(13.3);
    expect(midToDoom.phase).toBe("transition-to-doom");
    expect(midToDoom.ironBlur).toBeGreaterThan(0.2);
    expect(midToDoom.doomWeight).toBeGreaterThan(0);

    // Repeating seamless loop check
    const looped = computeLoginCinematicState(15.5);
    expect(looped.phase).toBe("doom");
    expect(looped.doomWeight).toBe(1);
  });

  it("respects prefers-reduced-motion in LoginCinematicBackground", () => {
    const origMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)",
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    render(<LoginCinematicBackground />);
    const bg = screen.getByTestId("login-cinematic-background");
    expect(bg).toHaveAttribute("data-reduced-motion", "true");
    expect(bg).toHaveAttribute("data-webgl-active", "false");
    window.matchMedia = origMatchMedia;
  });
});
