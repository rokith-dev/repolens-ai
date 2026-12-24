import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  Code2,
  FileArchive,
  GitBranch,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { DeleteRepoDialog } from "../components/DeleteRepoDialog";
import { StatusBadge } from "../components/StatusBadge";
import { useDeleteRepository, useRepositories } from "../hooks/useRepoLensApi";
import { extractApiError } from "../lib/api";
import { cn, formatRelativeTime, formatSourceLabel } from "../lib/utils";
import type { RepositoryResponse } from "../types/api";

interface RepositoriesPageProps {
  onOpenImport: () => void;
}

const STATUS_FILTERS = ["all", "completed", "processing", "pending", "failed"] as const;

export function RepositoriesPage({ onOpenImport }: RepositoriesPageProps) {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [repoToDelete, setRepoToDelete] = useState<RepositoryResponse | null>(null);
  const [banner, setBanner] = useState<{ type: "error" | "warning"; text: string } | null>(null);

  const reposQuery = useRepositories();
  const deleteMutation = useDeleteRepository();

  const allRepos = useMemo(
    () => reposQuery.data?.items ?? [],
    [reposQuery.data?.items]
  );

  const summary = useMemo(() => {
    let files = 0;
    let chunks = 0;
    for (const r of allRepos) {
      files += r.files_loaded;
      chunks += r.chunks_indexed;
    }
    return { count: allRepos.length, files, chunks };
  }, [allRepos]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allRepos.filter((repo) => {
      if (statusFilter !== "all" && repo.status.toLowerCase() !== statusFilter) {
        return false;
      }
      if (!q) return true;
      return (
        repo.name.toLowerCase().includes(q) ||
        repo.id.toLowerCase().includes(q) ||
        repo.source_url.toLowerCase().includes(q)
      );
    });
  }, [allRepos, search, statusFilter]);

  const handleConfirmDelete = async (repo: RepositoryResponse) => {
    setBanner(null);
    try {
      const res = await deleteMutation.mutateAsync(repo.id);
      if (res.warning) {
        setBanner({ type: "warning", text: res.warning });
      }
      setRepoToDelete(null);
    } catch (err) {
      setBanner({ type: "error", text: extractApiError(err) });
      setRepoToDelete(null);
    }
  };

  return (
    <div className="mx-auto max-w-[1200px] px-4 py-6 sm:px-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-text">
            Repositories
          </h1>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-text-muted">
            <span>{summary.count} repositories</span>
            <span>·</span>
            <span>{summary.files.toLocaleString()} indexed files</span>
            <span>·</span>
            <span>{summary.chunks.toLocaleString()} indexed chunks</span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => reposQuery.refetch()}
            disabled={reposQuery.isFetching}
            aria-label="Refresh repositories"
            className="inline-flex items-center gap-1.5 rounded-sm border border-border bg-surface px-2.5 py-1.5 text-[12px] text-text-secondary transition-colors hover:bg-hover hover:text-text disabled:opacity-50"
          >
            <RefreshCw
              className={cn("h-3.5 w-3.5", reposQuery.isFetching && "animate-spin")}
            />
            <span className="hidden sm:inline">Refresh</span>
          </button>
          <button
            type="button"
            onClick={onOpenImport}
            className="inline-flex items-center gap-1.5 rounded-sm bg-accent px-3 py-1.5 text-[12px] font-medium text-[#09090B] transition-opacity hover:opacity-90"
          >
            <Plus className="h-3.5 w-3.5" />
            Import repository
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={cn(
            "mt-4 flex items-center justify-between gap-2 rounded-sm border px-3 py-2 text-[12px]",
            banner.type === "error"
              ? "border-danger/30 bg-danger/10 text-danger"
              : "border-warning/30 bg-warning/10 text-warning"
          )}
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            {banner.text}
          </span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-[11px] underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Search and status filters */}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
        <div className="relative w-full max-w-[280px]">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-text-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter repositories..."
            aria-label="Filter repositories"
            className="w-full rounded-sm border border-border bg-surface py-1.5 pl-8 pr-2.5 text-[12px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {STATUS_FILTERS.map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={cn(
                "rounded-sm border px-2 py-1 text-[11px] capitalize transition-colors",
                statusFilter === st
                  ? "border-accent/40 bg-accent-muted font-medium text-accent"
                  : "border-border bg-surface text-text-secondary hover:bg-hover hover:text-text"
              )}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* Repository table */}
      <div className="mt-3 overflow-x-auto rounded-md border border-border bg-surface">
        {reposQuery.isLoading ? (
          <div className="p-8 text-center text-[12px] text-text-muted">
            Loading repositories...
          </div>
        ) : reposQuery.isError ? (
          <div className="p-8 text-center">
            <p className="text-[12px] text-danger">
              {extractApiError(reposQuery.error)}
            </p>
            <button
              type="button"
              onClick={() => reposQuery.refetch()}
              className="mt-3 rounded-sm border border-border px-3 py-1.5 text-[12px] text-text-secondary hover:bg-hover hover:text-text"
            >
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-10 text-center">
            <p className="text-[13px] font-medium text-text">
              {allRepos.length === 0 ? "No repositories indexed yet" : "No matching repositories"}
            </p>
            <p className="mt-1 text-[12px] text-text-muted">
              {allRepos.length === 0
                ? "Import a public GitHub repository or upload a ZIP archive to begin."
                : "Try adjusting your search or status filter."}
            </p>
            {allRepos.length === 0 && (
              <button
                type="button"
                onClick={onOpenImport}
                className="mt-4 inline-flex items-center gap-1.5 rounded-sm bg-accent px-3 py-1.5 text-[12px] font-medium text-[#09090B] hover:opacity-90"
              >
                <Plus className="h-3.5 w-3.5" />
                Import repository
              </button>
            )}
          </div>
        ) : (
          <table className="w-full min-w-[700px] border-collapse text-left">
            <thead>
              <tr className="border-b border-border bg-bg-secondary text-[11px] font-medium uppercase tracking-wider text-text-muted">
                <th className="px-3.5 py-2">Repository</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Files</th>
                <th className="px-3 py-2 text-right">Chunks</th>
                <th className="px-3 py-2">Updated</th>
                <th className="px-3.5 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-[12.5px]">
              {filtered.map((repo) => (
                <tr
                  key={repo.id}
                  className="group transition-colors hover:bg-hover/35"
                >
                  <td className="px-3.5 py-2.5">
                    <button
                      type="button"
                      onClick={() => navigate(`/workspace/${encodeURIComponent(repo.id)}`)}
                      className="block max-w-[340px] text-left"
                    >
                      <div className="flex items-center gap-2 font-medium text-text group-hover:text-accent">
                        {repo.source_type === "github" ? (
                          <GitBranch className="h-3.5 w-3.5 shrink-0 text-text-muted" />
                        ) : (
                          <FileArchive className="h-3.5 w-3.5 shrink-0 text-text-muted" />
                        )}
                        <span className="truncate">{repo.name}</span>
                      </div>
                      <div className="mt-0.5 truncate pl-5 font-mono text-[11px] text-text-muted">
                        {formatSourceLabel(repo.source_url)}
                      </div>
                      {repo.error_message && (
                        <div className="mt-1 truncate pl-5 text-[11px] text-danger" title={repo.error_message}>
                          {repo.error_message}
                        </div>
                      )}
                    </button>
                  </td>
                  <td className="px-3 py-2.5">
                    <StatusBadge status={repo.status} />
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-text-secondary">
                    {repo.files_loaded.toLocaleString()}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-text-secondary">
                    {repo.chunks_indexed.toLocaleString()}
                  </td>
                  <td className="px-3 py-2.5 text-[12px] text-text-muted">
                    {formatRelativeTime(repo.updated_at)}
                  </td>
                  <td className="px-3.5 py-2.5 text-right">
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() =>
                          navigate(`/workspace/${encodeURIComponent(repo.id)}`)
                        }
                        className="inline-flex items-center gap-1 rounded-sm border border-border bg-bg-secondary px-2 py-1 text-[11px] text-text-secondary hover:border-accent/50 hover:text-text"
                      >
                        <Code2 className="h-3 w-3" />
                        Open
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${repo.name}`}
                        onClick={() => setRepoToDelete(repo)}
                        className="rounded-sm border border-transparent p-1 text-text-muted hover:border-danger/30 hover:bg-danger/10 hover:text-danger"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <DeleteRepoDialog
        repository={repoToDelete}
        isDeleting={deleteMutation.isPending}
        onCancel={() => setRepoToDelete(null)}
        onConfirm={(repo) => void handleConfirmDelete(repo)}
      />
    </div>
  );
}
