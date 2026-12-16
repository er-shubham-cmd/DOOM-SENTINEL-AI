import "@testing-library/jest-dom";
import React from "react";
import { vi } from "vitest";

// Mock Monaco Editor for jsdom component tests
vi.mock("@monaco-editor/react", () => ({
  default: ({ value, onChange }: { value: string; onChange?: (v: string) => void }) =>
    React.createElement("textarea", {
      "data-testid": "monaco-mock-editor",
      value,
      onChange: (e: React.ChangeEvent<HTMLTextAreaElement>) => onChange?.(e.target.value),
    }),
  DiffEditor: ({ original, modified }: { original: string; modified: string }) =>
    React.createElement(
      "div",
      { "data-testid": "monaco-diff-mock" },
      React.createElement("pre", null, original),
      React.createElement("pre", null, modified)
    ),
}));
