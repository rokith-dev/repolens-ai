import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import {
  Code2,
  FolderTree,
  MessageSquare,
  Network,
  PanelLeft,
  PanelRight,
  Plus,
} from "lucide-react";
import { AssistantPanel } from "../components/AssistantPanel";
import { CodeViewer } from "../components/CodeViewer";
import { FileTree } from "../components/FileTree";
import { RepositoryGraph } from "../components/RepositoryGraph";
import { StatusBadge } from "../components/StatusBadge";
import {
  useRepositories,
  useRepository,
  useRepositoryFiles,
} from "../hooks/useRepoLensApi";
import { usePreferences } from "../hooks/usePreferences";
import { cn } from "../lib/utils";
import type { CitationResponse } from "../types/api";

interface WorkspacePageProps {
  onOpenImport: () => void;
}

export function WorkspacePage({ onOpenImport }: WorkspacePageProps) {
  const { repositoryId: routeRepoId } = useParams<{ repositoryId?: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { preferences } = usePreferences();

  const reposQuery = useRepositories();
  const repos = reposQuery.data?.items ?? [];

  const activeRepoId = routeRepoId ?? repos[0]?.id;
  const repoQuery = useRepository(activeRepoId);
  const filesQuery = useRepositoryFiles(activeRepoId);

  const [showExplorer, setShowExplorer] = useState(preferences.showExplorerByDefault);
  const [showAssistant, setShowAssistant] = useState(preferences.showAssistantByDefault);
  const [centerMode, setCenterMode] = useState<"code" | "graph">("code");
  const [mobileTab, setMobileTab] = useState<"files" | "code" | "assistant">("code");

  const [openTabs, setOpenTabs] = useState<string[]>([]);
  const [activeFile, setActiveFile] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<CitationResponse | null>(null);

  const sessionFromQuery = searchParams.get("session");

  // Reset open files when switching repositories.
  useEffect(() => {
    setOpenTabs([]);
    setActiveFile(null);
    setActiveCitation(null);
  }, [activeRepoId]);

  const handleOpenFile = (filePath: string) => {
    setOpenTabs((prev) => (prev.includes(filePath) ? prev : [...prev, filePath]));
    setActiveFile(filePath);
    setCenterMode("code");
    setMobileTab("code");
  };

  const handleCloseTab = (filePath: string) => {
    setOpenTabs((prev) => {
      const next = prev.filter((p) => p !== filePath);
      if (activeFile === filePath) {
        setActiveFile(next[next.length - 1] ?? null);
      }
      return next;
    });
    if (activeCitation?.file_path === filePath) {
      setActiveCitation(null);
    }
  };

  const handleCitationClick = (citation: CitationResponse) => {
    setActiveCitation(citation);
    handleOpenFile(citation.file_path);
  };

  if (!reposQuery.isLoading && repos.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center px-6 text-center">
        <Code2 className="mb-3 h-8 w-8 text-text-muted/60" />
        <p className="text-[14px] font-medium text-text">No repositories available</p>
        <p className="mt-1 max-w-[320px] text-[12px] text-text-muted">
          Import a GitHub repository or ZIP archive to explore files and ask grounded
          questions in the workspace.
        </p>
        <button
          type="button"
          onClick={onOpenImport}
          className="mt-4 inline-flex items-center gap-1.5 rounded-sm bg-accent px-3 py-1.5 text-[12px] font-medium text-[#09090B] hover:opacity-90"
        >
          <Plus className="h-3.5 w-3.5" />
          Import repository
        </button>
      </div>
    );
  }

  const activeRepo = repoQuery.data ?? repos.find((r) => r.id === activeRepoId);
  const files = filesQuery.data?.files ?? [];

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Compact Workspace Toolbar */}
      <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-border bg-bg-secondary px-3">
        <div className="flex min-w-0 items-center gap-2">
          <select
            aria-label="Select repository"
            value={activeRepoId ?? ""}
            onChange={(e) => {
              if (e.target.value) {
                navigate(`/workspace/${encodeURIComponent(e.target.value)}`);
              }
            }}
            className="max-w-[220px] rounded-sm border border-border bg-surface px-2 py-1 text-[12px] font-medium text-text focus:border-accent focus:outline-none"
          >
            {repos.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>

          {activeRepo && (
            <>
              <StatusBadge status={activeRepo.status} className="hidden sm:inline-flex" />
              <span className="hidden font-mono text-[11px] text-text-muted lg:inline">
                {activeRepo.files_loaded} files · {activeRepo.chunks_indexed} chunks
              </span>
            </>
          )}
        </div>

        <div className="flex items-center gap-1">
          {/* Code / Graph toggle */}
          <div className="mr-1 hidden items-center gap-0.5 rounded-sm border border-border bg-surface p-0.5 lg:flex">
            <button
              type="button"
              onClick={() => setCenterMode("code")}
              className={cn(
                "inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-[11px]",
                centerMode === "code"
                  ? "bg-accent-muted font-medium text-accent"
                  : "text-text-secondary hover:text-text"
              )}
            >
              <Code2 className="h-3 w-3" />
              Code
            </button>
            <button
              type="button"
              onClick={() => setCenterMode("graph")}
              className={cn(
                "inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-[11px]",
                centerMode === "graph"
                  ? "bg-accent-muted font-medium text-accent"
                  : "text-text-secondary hover:text-text"
              )}
            >
              <Network className="h-3 w-3" />
              Graph
            </button>
          </div>

          {/* Desktop panel toggles */}
          <button
            type="button"
            onClick={() => setShowExplorer((prev) => !prev)}
            aria-label="Toggle repository explorer"
            className={cn(
              "hidden rounded-sm border p-1 transition-colors lg:inline-flex",
              showExplorer
                ? "border-accent/40 bg-accent-muted text-accent"
                : "border-border bg-surface text-text-secondary hover:text-text"
            )}
          >
            <PanelLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setShowAssistant((prev) => !prev)}
            aria-label="Toggle AI assistant"
            className={cn(
              "hidden rounded-sm border p-1 transition-colors lg:inline-flex",
              showAssistant
                ? "border-accent/40 bg-accent-muted text-accent"
                : "border-border bg-surface text-text-secondary hover:text-text"
            )}
          >
            <PanelRight className="h-3.5 w-3.5" />
          </button>

          {/* Mobile/tablet switcher */}
          <div className="flex items-center gap-0.5 rounded-sm border border-border bg-surface p-0.5 lg:hidden">
            {(
              [
                { id: "files", label: "Files", icon: FolderTree },
                { id: "code", label: "Code", icon: Code2 },
                { id: "assistant", label: "Ask", icon: MessageSquare },
              ] as const
            ).map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => setMobileTab(id)}
                className={cn(
                  "inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-[11px]",
                  mobileTab === id
                    ? "bg-accent-muted font-medium text-accent"
                    : "text-text-secondary"
                )}
              >
                <Icon className="h-3 w-3" />
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Desktop 3-panel resizable IDE layout */}
      <div className="hidden min-h-0 flex-1 lg:flex">
        <PanelGroup direction="horizontal" autoSaveId="repolens-workspace-layout">
          {showExplorer && (
            <>
              <Panel defaultSize={20} minSize={14} maxSize={36}>
                <div className="flex h-full flex-col border-r border-border bg-bg-secondary">
                  <div className="flex h-9 shrink-0 items-center justify-between border-b border-border px-3">
                    <span className="text-[11px] font-medium uppercase tracking-wider text-text-muted">
                      Explorer
                    </span>
                    <span className="font-mono text-[10px] text-text-muted">
                      {files.length}
                    </span>
                  </div>
                  <div className="min-h-0 flex-1">
                    <FileTree
                      files={files}
                      selectedPath={activeFile}
                      onSelectFile={handleOpenFile}
                      isLoading={filesQuery.isLoading}
                    />
                  </div>
                </div>
              </Panel>
              <PanelResizeHandle className="panel-resize-handle w-[1px]" />
            </>
          )}

          <Panel defaultSize={50} minSize={30}>
            {activeRepoId ? (
              centerMode === "graph" ? (
                <RepositoryGraph
                  repositoryId={activeRepoId}
                  onOpenSource={(filePath, line) => {
                    if (line) {
                      setActiveCitation({
                        citation_id: "SYM",
                        file_path: filePath,
                        start_line: line,
                        end_line: line,
                        symbol_name: null,
                        language: "",
                        score: 1,
                        snippet: "",
                      });
                    }
                    handleOpenFile(filePath);
                  }}
                />
              ) : (
                <CodeViewer
                  repositoryId={activeRepoId}
                  openTabs={openTabs}
                  activeFile={activeFile}
                  activeCitation={activeCitation}
                  onSelectTab={setActiveFile}
                  onCloseTab={handleCloseTab}
                />
              )
            ) : null}
          </Panel>

          {showAssistant && (
            <>
              <PanelResizeHandle className="panel-resize-handle w-[1px]" />
              <Panel defaultSize={30} minSize={20} maxSize={45}>
                {activeRepoId && activeRepo ? (
                  <div className="h-full border-l border-border">
                    <AssistantPanel
                      repositoryId={activeRepoId}
                      repositoryName={activeRepo.name}
                      repositoryReady={activeRepo.status === "completed"}
                      selectedFile={activeFile}
                      initialSessionId={sessionFromQuery}
                      activeCitation={activeCitation}
                      onCitationClick={handleCitationClick}
                    />
                  </div>
                ) : null}
              </Panel>
            </>
          )}
        </PanelGroup>
      </div>

      {/* Responsive single-panel view for smaller viewports */}
      <div className="min-h-0 flex-1 lg:hidden">
        {mobileTab === "files" && (
          <FileTree
            files={files}
            selectedPath={activeFile}
            onSelectFile={handleOpenFile}
            isLoading={filesQuery.isLoading}
          />
        )}
        {mobileTab === "code" && activeRepoId && (
          <CodeViewer
            repositoryId={activeRepoId}
            openTabs={openTabs}
            activeFile={activeFile}
            activeCitation={activeCitation}
            onSelectTab={setActiveFile}
            onCloseTab={handleCloseTab}
          />
        )}
        {mobileTab === "assistant" && activeRepoId && activeRepo && (
          <AssistantPanel
            repositoryId={activeRepoId}
            repositoryName={activeRepo.name}
            repositoryReady={activeRepo.status === "completed"}
            selectedFile={activeFile}
            initialSessionId={sessionFromQuery}
            activeCitation={activeCitation}
            onCitationClick={handleCitationClick}
          />
        )}
      </div>
    </div>
  );
}
