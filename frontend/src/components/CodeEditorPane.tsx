import React, { useEffect, useRef, useState } from "react";
import Editor, { OnMount } from "@monaco-editor/react";
import {
  Check,
  ClipboardPaste,
  Copy,
  Download,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/Primitives";
import { LANGUAGE_META, SupportedLanguage } from "@/utils/examples";

interface CodeEditorPaneProps {
  code: string;
  language: string;
  filename: string;
  highlightLine?: number | null;
  height?: string;
  readOnly?: boolean;
  onChange: (value: string) => void;
  onClear?: () => void;
}

export function CodeEditorPane({
  code,
  language,
  filename,
  highlightLine,
  height = "460px",
  readOnly = false,
  onChange,
  onClear,
}: CodeEditorPaneProps) {
  const editorRef = useRef<any>(null);
  const monacoRef = useRef<any>(null);
  const decorationsRef = useRef<string[]>([]);
  const [copied, setCopied] = useState(false);
  const [clipboardNotice, setClipboardNotice] = useState<string | null>(null);

  const monacoLanguage =
    LANGUAGE_META[language as SupportedLanguage]?.monacoId || "python";

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
  };

  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco) return;

    if (highlightLine && highlightLine > 0) {
      editor.revealLineInCenter(highlightLine);
      editor.setPosition({ lineNumber: highlightLine, column: 1 });
      decorationsRef.current = editor.deltaDecorations(decorationsRef.current, [
        {
          range: new monaco.Range(highlightLine, 1, highlightLine, 1),
          options: {
            isWholeLine: true,
            className: "monaco-highlight-line",
            glyphMarginClassName: "monaco-highlight-glyph",
          },
        },
      ]);
    } else {
      decorationsRef.current = editor.deltaDecorations(decorationsRef.current, []);
    }
  }, [highlightLine, code]);

  const handleCopy = async () => {
    setClipboardNotice(null);
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = code;
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      const ok = document.execCommand("copy");
      textarea.remove();
      if (ok) {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      } else {
        setClipboardNotice("Clipboard copy blocked by browser — select code and press Ctrl+C.");
      }
    }
  };

  const handlePaste = async () => {
    setClipboardNotice(null);
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        onChange(text);
      } else {
        setClipboardNotice("Clipboard is empty. Copy source code first or paste directly with Ctrl+V.");
      }
    } catch {
      setClipboardNotice("Browser blocked clipboard read — click inside the editor and press Ctrl+V.");
    }
  };

  const handleFormat = () => {
    editorRef.current?.getAction("editor.action.formatDocument")?.run();
  };

  const handleDownload = () => {
    const blob = new Blob([code], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename || "code.txt";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="min-w-0 w-full overflow-hidden rounded-xl border border-border bg-canvas">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-panel/70 px-3 py-2">
        <div className="flex items-center gap-2 text-xs text-slate-300">
          <span className="inline-block h-2 w-2 rounded-full bg-accentCyan" />
          <span className="font-mono font-medium">{filename}</span>
          <span className="text-slate-500">({code.split("\n").length} lines)</span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button type="button" variant="ghost" size="sm" onClick={handleFormat} title="Format document">
            <Sparkles className="h-3.5 w-3.5" /> Format
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={handlePaste} title="Paste from clipboard">
            <ClipboardPaste className="h-3.5 w-3.5" /> Paste
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={handleCopy} title="Copy code">
            {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? "Copied" : "Copy"}
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={handleDownload} title="Download edited code">
            <Download className="h-3.5 w-3.5" /> Save
          </Button>
          {onClear && (
            <Button type="button" variant="ghost" size="sm" onClick={onClear} title="Clear editor">
              <Trash2 className="h-3.5 w-3.5 text-red-400" /> Clear
            </Button>
          )}
        </div>
      </div>

      {clipboardNotice && (
        <div className="border-b border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-200">
          {clipboardNotice}
        </div>
      )}

      <div className="relative w-full min-w-0 max-w-full overflow-hidden" style={{ contain: "inline-size" }}>
        <Editor
          height={height}
          language={monacoLanguage}
          value={code}
          theme="vs-dark"
          onMount={handleMount}
          onChange={(val) => onChange(val ?? "")}
          options={{
            readOnly,
            fontSize: 13,
            fontFamily: "'JetBrains Mono', monospace",
            minimap: { enabled: false },
            lineNumbers: "on",
            automaticLayout: true,
            autoIndent: "full",
            tabSize: 4,
            scrollBeyondLastLine: false,
            glyphMargin: true,
            padding: { top: 12, bottom: 12 },
          }}
        />
      </div>
    </div>
  );
}
