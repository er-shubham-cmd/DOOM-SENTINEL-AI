import React, { useRef, useState } from "react";
import { FileCode, FolderArchive, Trash2, UploadCloud, X } from "lucide-react";
import { Badge, Button } from "@/components/ui/Primitives";
import { formatBytes } from "@/utils/cn";

export interface SelectedSourceFile {
  file: File;
  name: string;
  size: number;
  language: string;
  preview: string;
}

const EXT_TO_LANG: Record<string, string> = {
  ".py": "python",
  ".js": "javascript",
  ".jsx": "javascript",
  ".ts": "typescript",
  ".tsx": "typescript",
  ".java": "java",
  ".cpp": "cpp",
  ".c": "c",
  ".h": "c",
  ".hpp": "cpp",
  ".go": "go",
  ".php": "php",
};

const MAX_FILE_BYTES = 524288; // 512 KB
const MAX_ZIP_BYTES = 5 * 1024 * 1024; // 5 MB

interface FileUploadZoneProps {
  selectedFiles: SelectedSourceFile[];
  zipArchive: File | null;
  onFilesSelected: (files: SelectedSourceFile[], rawPreviewCode?: { code: string; filename: string; language: string }) => void;
  onZipSelected: (zip: File | null) => void;
  onClearAll: () => void;
}

export function FileUploadZone({
  selectedFiles,
  zipArchive,
  onFilesSelected,
  onZipSelected,
  onClearAll,
}: FileUploadZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const processFileList = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setError(null);

    const files = Array.from(fileList);
    if (files.length === 1 && files[0].name.toLowerCase().endsWith(".zip")) {
      const zip = files[0];
      if (zip.size === 0 || zip.size > MAX_ZIP_BYTES) {
        setError("ZIP archive must be between 1 byte and 5 MB.");
        return;
      }
      onFilesSelected([]);
      onZipSelected(zip);
      return;
    }

    const validated: SelectedSourceFile[] = [];
    let firstCodePayload: { code: string; filename: string; language: string } | undefined;

    for (const file of files) {
      const lower = file.name.toLowerCase();
      const dotIdx = lower.lastIndexOf(".");
      const ext = dotIdx >= 0 ? lower.slice(dotIdx) : "";
      const lang = EXT_TO_LANG[ext];

      if (!lang) {
        setError(
          `Unsupported file '${file.name}'. Allowed: .py, .js, .jsx, .ts, .tsx, .java, .cpp, .c, .h, .hpp, .go, .php (or .zip project archive).`
        );
        return;
      }
      if (file.size === 0 || file.size > MAX_FILE_BYTES) {
        setError(`File '${file.name}' must be non-empty and under 512 KB.`);
        return;
      }

      const buffer = await file.arrayBuffer();
      const bytes = new Uint8Array(buffer);
      if (bytes.slice(0, 4096).includes(0)) {
        setError(`Binary content detected in '${file.name}'. Only valid source text is accepted.`);
        return;
      }

      let text: string;
      try {
        text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        setError(`File '${file.name}' is not valid UTF-8 encoded text.`);
        return;
      }

      validated.push({
        file,
        name: file.name,
        size: file.size,
        language: lang,
        preview: text.split("\n").slice(0, 12).join("\n"),
      });

      if (!firstCodePayload) {
        firstCodePayload = { code: text, filename: file.name, language: lang };
      }
    }

    onZipSelected(null);
    onFilesSelected([...selectedFiles, ...validated].slice(0, 25), firstCodePayload);
  };

  const removeFile = (index: number) => {
    const next = selectedFiles.filter((_, idx) => idx !== index);
    onFilesSelected(next);
  };

  return (
    <div className="space-y-4">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void processFileList(e.dataTransfer.files);
        }}
        className={`rounded-xl border-2 border-dashed p-6 text-center transition-colors ${
          dragging
            ? "border-accentCyan bg-accentCyan/10"
            : "border-border bg-canvas/70 hover:border-slate-600"
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".py,.js,.jsx,.ts,.tsx,.java,.cpp,.c,.h,.hpp,.go,.php,.zip"
          className="hidden"
          onChange={(e) => {
            void processFileList(e.target.files);
            e.target.value = "";
          }}
        />
        <UploadCloud className="mx-auto h-10 w-10 text-accentBlue" />
        <p className="mt-3 text-sm font-medium text-slate-200">
          Drag & drop source files or a project <span className="font-mono text-accentCyan">.zip</span> here
        </p>
        <p className="mt-1 text-xs text-slate-400">
          Supports .py, .js, .jsx, .ts, .tsx, .java, .cpp, .c, .h, .hpp, .go, .php (max 512 KB/file) or .zip (max 5 MB)
        </p>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={() => inputRef.current?.click()}>
            Browse Files
          </Button>
          {(selectedFiles.length > 0 || zipArchive) && (
            <>
              <Button type="button" variant="outline" size="sm" onClick={() => inputRef.current?.click()}>
                Upload Another File
              </Button>
              <Button type="button" variant="danger" size="sm" onClick={onClearAll}>
                <Trash2 className="h-3.5 w-3.5" /> Clear Upload
              </Button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
          {error}
        </div>
      )}

      {zipArchive && (
        <div className="flex items-center justify-between rounded-xl border border-border bg-panel p-4">
          <div className="flex items-center gap-3">
            <FolderArchive className="h-5 w-5 text-accentViolet" />
            <div>
              <p className="font-mono text-sm font-medium text-slate-100">{zipArchive.name}</p>
              <p className="text-xs text-slate-400">
                {formatBytes(zipArchive.size)} • ZIP Archive (Path-traversal & size checked on server)
              </p>
            </div>
          </div>
          <Button type="button" variant="ghost" size="sm" onClick={() => onZipSelected(null)}>
            <X className="h-4 w-4" /> Remove
          </Button>
        </div>
      )}

      {selectedFiles.length > 0 && (
        <div className="space-y-3">
          {selectedFiles.map((item, index) => (
            <div
              key={`${item.name}-${index}`}
              className="rounded-xl border border-border bg-panel/60 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <FileCode className="h-4 w-4 text-accentCyan" />
                  <span className="font-mono text-sm font-medium text-slate-100">{item.name}</span>
                  <Badge className="border-accentBlue/30 bg-accentBlue/10 text-blue-300">
                    {item.language.toUpperCase()}
                  </Badge>
                  <span className="text-xs text-slate-400">{formatBytes(item.size)}</span>
                </div>
                <Button type="button" variant="ghost" size="sm" onClick={() => removeFile(index)}>
                  <X className="h-4 w-4" /> Remove
                </Button>
              </div>
              <pre className="mt-3 max-h-40 overflow-auto rounded-lg border border-border bg-canvas p-3 font-mono text-xs text-slate-300">
                {item.preview}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
