import { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import { Check, Copy, FileCode, Info, X } from "lucide-react";
import type { editor as MonacoEditorNS } from "monaco-editor";
import { useRepositoryFileContent } from "../hooks/useRepoLensApi";
import { useTheme } from "../hooks/useTheme";
import { extractApiError } from "../lib/api";
import { cn, monacoLanguageFromPath } from "../lib/utils";
import type { CitationResponse } from "../types/api";

const LazyMonacoEditor = lazy(() => import("@monaco-editor/react"));

interface CodeViewerProps {
  repositoryId: string;
  openTabs: string[];
  activeFile: string | null;
  activeCitation: CitationResponse | null;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
}

export function CodeViewer({
  repositoryId,
  openTabs,
  activeFile,
  activeCitation,
  onSelectTab,
  onCloseTab,
}: CodeViewerProps) {
  const { theme } = useTheme();
  const [copied, setCopied] = useState(false);
  const editorRef = useRef<MonacoEditorNS.IStandaloneCodeEditor | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const contentQuery = useRepositoryFileContent(repositoryId, activeFile);

  const highlightRange = useMemo(
    () =>
      activeCitation && activeFile && activeCitation.file_path === activeFile
        ? { start: activeCitation.start_line, end: activeCitation.end_line }
        : null,
    [activeCitation, activeFile]
  );

  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;

    if (!highlightRange) {
      decorationsRef.current = editor.deltaDecorations(decorationsRef.current, []);
      return;
    }

    const startLine = Math.max(1, highlightRange.start);
    const endLine = Math.max(startLine, highlightRange.end);
    decorationsRef.current = editor.deltaDecorations(decorationsRef.current, [
      {
        range: {
          startLineNumber: startLine,
          startColumn: 1,
          endLineNumber: endLine,
          endColumn: 1,
        },
        options: {
          isWholeLine: true,
          className: "repolens-cited-line",
          linesDecorationsClassName: "repolens-cited-glyph",
        },
      },
    ]);
    editor.revealLineInCenter(startLine);
  }, [highlightRange, contentQuery.data?.content]);

  const handleCopy = async () => {
    const text =
      contentQuery.data?.content ??
      (activeCitation && activeCitation.file_path === activeFile
        ? activeCitation.snippet
        : "");
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  if (!activeFile) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-bg px-6 text-center">
        <FileCode className="mb-3 h-8 w-8 text-text-muted/60" />
        <p className="text-[13px] font-medium text-text">No file selected</p>
        <p className="mt-1 max-w-[300px] text-[12px] text-text-muted">
          Choose a file from the explorer or click any citation in the assistant to
          inspect referenced source code.
        </p>
      </div>
    );
  }

  const breadcrumbs = activeFile.split("/");
  const fallbackSnippet =
    activeCitation && activeCitation.file_path === activeFile
      ? activeCitation.snippet
      : null;

  return (
    <div className="flex h-full flex-col bg-bg">
      {/* File tabs */}
      <div className="flex h-9 shrink-0 items-center overflow-x-auto border-b border-border bg-bg-secondary">
        {openTabs.map((tabPath) => {
          const name = tabPath.split("/").pop() ?? tabPath;
          const isActive = tabPath === activeFile;
          return (
            <div
              key={tabPath}
              className={cn(
                "group flex h-full shrink-0 items-center gap-1.5 border-r border-border px-2.5 text-[11.5px] transition-colors",
                isActive
                  ? "bg-bg text-text border-t-2 border-t-accent"
                  : "text-text-secondary hover:bg-hover/40 hover:text-text"
              )}
            >
              <button
                type="button"
                onClick={() => onSelectTab(tabPath)}
                className="font-mono truncate max-w-[160px]"
                title={tabPath}
              >
                {name}
              </button>
              <button
                type="button"
                aria-label={`Close ${name}`}
                onClick={() => onCloseTab(tabPath)}
                className="rounded-sm p-0.5 text-text-muted opacity-60 hover:bg-hover hover:text-text hover:opacity-100"
              >
                <X className="h-3 w-3" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Breadcrumb & actions bar */}
      <div className="flex h-8 shrink-0 items-center justify-between gap-2 border-b border-border bg-surface px-3">
        <div className="flex min-w-0 items-center gap-1 font-mono text-[11px] text-text-muted">
          {breadcrumbs.map((part, idx) => (
            <span key={`${part}-${idx}`} className="flex min-w-0 items-center gap-1">
              {idx > 0 && <span>/</span>}
              <span
                className={cn(
                  "truncate",
                  idx === breadcrumbs.length - 1 ? "text-text" : "text-text-muted"
                )}
              >
                {part}
              </span>
            </span>
          ))}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {contentQuery.data && (
            <span className="hidden font-mono text-[10px] text-text-muted sm:inline">
              {contentQuery.data.language} · {contentQuery.data.line_count} lines
            </span>
          )}
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 rounded-sm border border-border px-2 py-0.5 text-[11px] text-text-secondary hover:bg-hover hover:text-text"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-accent" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                Copy
              </>
            )}
          </button>
        </div>
      </div>

      {/* Citation context banner */}
      {highlightRange && activeCitation && (
        <div className="flex items-center justify-between gap-2 border-b border-accent/25 bg-accent-muted px-3 py-1.5 text-[11px]">
          <div className="flex min-w-0 items-center gap-2">
            <span className="rounded-sm border border-accent/40 bg-bg px-1.5 py-0.5 font-mono text-[10px] font-medium text-accent">
              {activeCitation.citation_id}
            </span>
            <span className="truncate text-text">
              Lines {activeCitation.start_line}–{activeCitation.end_line}
              {activeCitation.symbol_name ? ` · ${activeCitation.symbol_name}` : ""}
            </span>
          </div>
          <span className="shrink-0 font-mono text-[10px] text-text-secondary">
            similarity {activeCitation.score.toFixed(3)}
          </span>
        </div>
      )}

      {/* Editor body */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {contentQuery.isLoading ? (
          <div className="flex h-full items-center justify-center text-[12px] text-text-muted">
            Loading source file...
          </div>
        ) : contentQuery.isError ? (
          <div className="flex h-full flex-col overflow-y-auto p-4">
            <div className="flex items-start gap-2 rounded-sm border border-warning/30 bg-warning/10 p-3 text-[12px] text-warning">
              <Info className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <div className="font-medium">Full source file unavailable</div>
                <p className="mt-0.5 text-text-secondary">
                  {extractApiError(contentQuery.error)}
                </p>
              </div>
            </div>

            {fallbackSnippet && (
              <div className="mt-4">
                <div className="mb-1.5 font-mono text-[11px] text-text-muted">
                  Retrieved citation snippet ({activeCitation?.file_path}:
                  {activeCitation?.start_line}-{activeCitation?.end_line})
                </div>
                <pre className="overflow-x-auto rounded-sm border border-border bg-bg-secondary p-3 font-mono text-[12px] leading-relaxed text-text">
                  <code>{fallbackSnippet}</code>
                </pre>
              </div>
            )}
          </div>
        ) : contentQuery.data ? (
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-[12px] text-text-muted">
                Loading editor...
              </div>
            }
          >
            <LazyMonacoEditor
              height="100%"
              language={monacoLanguageFromPath(
                activeFile,
                contentQuery.data.language
              )}
              value={contentQuery.data.content}
              theme={theme === "dark" ? "vs-dark" : "light"}
              onMount={(editor) => {
                editorRef.current = editor;
                if (highlightRange) {
                  const startLine = Math.max(1, highlightRange.start);
                  const endLine = Math.max(startLine, highlightRange.end);
                  decorationsRef.current = editor.deltaDecorations(
                    decorationsRef.current,
                    [
                      {
                        range: {
                          startLineNumber: startLine,
                          startColumn: 1,
                          endLineNumber: endLine,
                          endColumn: 1,
                        },
                        options: {
                          isWholeLine: true,
                          className: "repolens-cited-line",
                          linesDecorationsClassName: "repolens-cited-glyph",
                        },
                      },
                    ]
                  );
                  editor.revealLineInCenter(startLine);
                }
              }}
              options={{
                readOnly: true,
                domReadOnly: true,
                fontFamily: '"JetBrains Mono", ui-monospace, Consolas, monospace',
                fontSize: 12,
                lineHeight: 19,
                minimap: { enabled: false },
                scrollBeyondLastLine: false,
                wordWrap: "off",
                renderLineHighlight: "gutter",
                automaticLayout: true,
                padding: { top: 8, bottom: 8 },
              }}
            />
          </Suspense>
        ) : null}
      </div>
    </div>
  );
}
