import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "@/hooks/useAuth";
import { LandingPage } from "@/pages/LandingPage";
import { AuthPage } from "@/pages/AuthPage";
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
});
