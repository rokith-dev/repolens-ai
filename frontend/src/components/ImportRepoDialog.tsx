import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import * as Tabs from "@radix-ui/react-tabs";
import { ArrowRight, FileArchive, GitBranch, Upload, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { extractApiError } from "../lib/api";
import { cn, isValidGitHubUrl } from "../lib/utils";
import {
  queryKeys,
  useImportGitHub,
  useRepositoryStatus,
  useUploadZip,
} from "../hooks/useRepoLensApi";
import { StatusBadge } from "./StatusBadge";

interface ImportRepoDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const MAX_ZIP_MB = 200;

export function ImportRepoDialog({ open, onOpenChange }: ImportRepoDialogProps) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [tab, setTab] = useState<"github" | "zip">("github");
  const [githubUrl, setGithubUrl] = useState("");
  const [githubName, setGithubName] = useState("");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [zipName, setZipName] = useState("");
  const [uploadPercent, setUploadPercent] = useState<number | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeRepoId, setActiveRepoId] = useState<string | null>(null);
  const [activeRepoName, setActiveRepoName] = useState<string>("");

  const githubMutation = useImportGitHub();
  const zipMutation = useUploadZip();
  const statusQuery = useRepositoryStatus(activeRepoId, Boolean(activeRepoId));
  const currentStatus = statusQuery.data?.status;

  useEffect(() => {
    if (currentStatus === "completed" || currentStatus === "failed") {
      qc.invalidateQueries({ queryKey: queryKeys.repositories });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    }
  }, [currentStatus, qc]);

  const resetForm = () => {
    setGithubUrl("");
    setGithubName("");
    setZipFile(null);
    setZipName("");
    setUploadPercent(null);
    setError(null);
    setActiveRepoId(null);
    setActiveRepoName("");
    setIsDragging(false);
  };

  const handleClose = (nextOpen: boolean) => {
    if (!nextOpen) {
      resetForm();
    }
    onOpenChange(nextOpen);
  };

  const validateAndSelectFile = (file: File | null) => {
    setError(null);
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".zip")) {
      setError("Only .zip archive files are supported.");
      return;
    }
    if (file.size === 0) {
      setError("The selected ZIP archive is empty.");
      return;
    }
    if (file.size > MAX_ZIP_MB * 1024 * 1024) {
      setError(`Archive exceeds the ${MAX_ZIP_MB} MB upload limit.`);
      return;
    }
    setZipFile(file);
    if (!zipName) {
      setZipName(file.name.replace(/\.zip$/i, ""));
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    validateAndSelectFile(event.dataTransfer.files?.[0] ?? null);
  };

  const handleGitHubSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!isValidGitHubUrl(githubUrl)) {
      setError("Enter a valid public HTTPS GitHub URL (e.g., https://github.com/owner/repo).");
      return;
    }
    try {
      const created = await githubMutation.mutateAsync({
        url: githubUrl.trim(),
        name: githubName.trim() || undefined,
      });
      setActiveRepoId(created.id);
      setActiveRepoName(created.name);
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  const handleZipSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!zipFile) {
      setError("Select a .zip repository archive to upload.");
      return;
    }
    setUploadPercent(0);
    try {
      const created = await zipMutation.mutateAsync({
        file: zipFile,
        name: zipName.trim() || undefined,
        onUploadProgress: (pct) => setUploadPercent(pct),
      });
      setActiveRepoId(created.id);
      setActiveRepoName(created.name);
    } catch (err) {
      setUploadPercent(null);
      setError(extractApiError(err));
    }
  };

  const isSubmitting = githubMutation.isPending || zipMutation.isPending;

  return (
    <Dialog.Root open={open} onOpenChange={handleClose}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content className="fixed left-1/2 top-[16vh] z-50 w-[min(480px,calc(100vw-32px))] -translate-x-1/2 rounded-md border border-border bg-surface p-0 text-text">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <div>
              <Dialog.Title className="text-[14px] font-semibold">
                Import repository
              </Dialog.Title>
              <Dialog.Description className="text-[12px] text-text-muted">
                Clone a public GitHub repository or upload a ZIP archive to index.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close import dialog"
                className="rounded-sm p-1 text-text-muted hover:bg-hover hover:text-text"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          {activeRepoId ? (
            <div className="space-y-4 p-4">
              <div className="rounded-sm border border-border bg-bg-secondary p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-text">
                    {activeRepoName}
                  </span>
                  <StatusBadge status={currentStatus ?? "pending"} />
                </div>
                <div className="mt-1 font-mono text-[11px] text-text-muted">
                  id: {activeRepoId}
                </div>

                {statusQuery.data?.latest_job && (
                  <div className="mt-3 grid grid-cols-3 gap-2 border-t border-border pt-2.5 text-[11px]">
                    <div>
                      <div className="text-text-muted">Files</div>
                      <div className="font-mono text-text">
                        {statusQuery.data.latest_job.files_loaded}
                      </div>
                    </div>
                    <div>
                      <div className="text-text-muted">Chunks</div>
                      <div className="font-mono text-text">
                        {statusQuery.data.latest_job.chunks_indexed}
                      </div>
                    </div>
                    <div>
                      <div className="text-text-muted">Elapsed</div>
                      <div className="font-mono text-text">
                        {statusQuery.data.latest_job.elapsed_seconds !== null
                          ? `${statusQuery.data.latest_job.elapsed_seconds.toFixed(2)}s`
                          : "—"}
                      </div>
                    </div>
                  </div>
                )}

                {statusQuery.data?.error_message && (
                  <div className="mt-3 rounded-sm border border-danger/30 bg-danger/10 p-2 text-[11px] text-danger">
                    {statusQuery.data.error_message}
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={resetForm}
                  className="rounded-sm border border-border px-3 py-1.5 text-[12px] text-text-secondary hover:bg-hover hover:text-text"
                >
                  Import another
                </button>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleClose(false)}
                    className="rounded-sm border border-border px-3 py-1.5 text-[12px] text-text-secondary hover:bg-hover hover:text-text"
                  >
                    Close
                  </button>
                  {currentStatus === "completed" && (
                    <button
                      type="button"
                      onClick={() => {
                        const target = activeRepoId;
                        handleClose(false);
                        navigate(`/workspace/${encodeURIComponent(target)}`);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-sm bg-accent px-3 py-1.5 text-[12px] font-medium text-[#09090B] hover:opacity-90"
                    >
                      Open workspace
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <Tabs.Root
              value={tab}
              onValueChange={(val) => {
                setTab(val as "github" | "zip");
                setError(null);
              }}
            >
              <Tabs.List className="flex border-b border-border px-4">
                <Tabs.Trigger
                  value="github"
                  className="inline-flex items-center gap-1.5 border-b-2 border-transparent px-3 py-2 text-[12px] font-medium text-text-muted data-[state=active]:border-accent data-[state=active]:text-text"
                >
                  <GitBranch className="h-3.5 w-3.5" />
                  GitHub repository
                </Tabs.Trigger>
                <Tabs.Trigger
                  value="zip"
                  className="inline-flex items-center gap-1.5 border-b-2 border-transparent px-3 py-2 text-[12px] font-medium text-text-muted data-[state=active]:border-accent data-[state=active]:text-text"
                >
                  <FileArchive className="h-3.5 w-3.5" />
                  ZIP archive
                </Tabs.Trigger>
              </Tabs.List>

              <Tabs.Content value="github" className="p-4">
                <form onSubmit={handleGitHubSubmit} className="space-y-3">
                  <div>
                    <label
                      htmlFor="github-url"
                      className="mb-1 block text-[12px] font-medium text-text-secondary"
                    >
                      GitHub repository URL
                    </label>
                    <input
                      id="github-url"
                      type="url"
                      required
                      value={githubUrl}
                      onChange={(e) => setGithubUrl(e.target.value)}
                      placeholder="https://github.com/pallets/itsdangerous"
                      className="w-full rounded-sm border border-border bg-bg-secondary px-2.5 py-1.5 font-mono text-[12px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="github-name"
                      className="mb-1 block text-[12px] font-medium text-text-secondary"
                    >
                      Display name <span className="text-text-muted">(optional)</span>
                    </label>
                    <input
                      id="github-name"
                      type="text"
                      value={githubName}
                      onChange={(e) => setGithubName(e.target.value)}
                      placeholder="Derived from repository URL"
                      className="w-full rounded-sm border border-border bg-bg-secondary px-2.5 py-1.5 text-[12px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
                    />
                  </div>

                  {error && (
                    <div className="rounded-sm border border-danger/30 bg-danger/10 px-2.5 py-1.5 text-[12px] text-danger">
                      {error}
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => handleClose(false)}
                      className="rounded-sm border border-border px-3 py-1.5 text-[12px] text-text-secondary hover:bg-hover"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={isSubmitting}
                      className="rounded-sm bg-accent px-3 py-1.5 text-[12px] font-medium text-[#09090B] hover:opacity-90 disabled:opacity-50"
                    >
                      {isSubmitting ? "Submitting..." : "Clone & index"}
                    </button>
                  </div>
                </form>
              </Tabs.Content>

              <Tabs.Content value="zip" className="p-4">
                <form onSubmit={handleZipSubmit} className="space-y-3">
                  <div
                    onDragOver={(e) => {
                      e.preventDefault();
                      setIsDragging(true);
                    }}
                    onDragLeave={() => setIsDragging(false)}
                    onDrop={handleDrop}
                    onClick={() => fileInputRef.current?.click()}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        fileInputRef.current?.click();
                      }
                    }}
                    className={cn(
                      "flex cursor-pointer flex-col items-center justify-center rounded-sm border border-dashed px-4 py-6 text-center transition-colors",
                      isDragging
                        ? "border-accent bg-accent-muted"
                        : "border-border bg-bg-secondary hover:border-text-muted"
                    )}
                  >
                    <Upload className="mb-2 h-5 w-5 text-text-muted" />
                    <p className="text-[12px] text-text">
                      {zipFile
                        ? zipFile.name
                        : "Drop a .zip archive here or click to browse"}
                    </p>
                    <p className="mt-0.5 text-[11px] text-text-muted">
                      {zipFile
                        ? `${(zipFile.size / (1024 * 1024)).toFixed(2)} MB selected`
                        : `Max ${MAX_ZIP_MB} MB · Extracted safely without executing code`}
                    </p>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".zip,application/zip"
                      className="hidden"
                      onChange={(e) => validateAndSelectFile(e.target.files?.[0] ?? null)}
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="zip-name"
                      className="mb-1 block text-[12px] font-medium text-text-secondary"
                    >
                      Display name <span className="text-text-muted">(optional)</span>
                    </label>
                    <input
                      id="zip-name"
                      type="text"
                      value={zipName}
                      onChange={(e) => setZipName(e.target.value)}
                      placeholder="Derived from filename"
                      className="w-full rounded-sm border border-border bg-bg-secondary px-2.5 py-1.5 text-[12px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
                    />
                  </div>

                  {uploadPercent !== null && (
                    <div className="space-y-1">
                      <div className="flex justify-between text-[11px] text-text-muted">
                        <span>Uploading archive...</span>
                        <span className="font-mono">{uploadPercent}%</span>
                      </div>
                      <div className="h-1 w-full overflow-hidden rounded-sm bg-hover">
                        <div
                          className="h-full bg-accent transition-all duration-150"
                          style={{ width: `${uploadPercent}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {error && (
                    <div className="rounded-sm border border-danger/30 bg-danger/10 px-2.5 py-1.5 text-[12px] text-danger">
                      {error}
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => handleClose(false)}
                      className="rounded-sm border border-border px-3 py-1.5 text-[12px] text-text-secondary hover:bg-hover"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={isSubmitting || !zipFile}
                      className="rounded-sm bg-accent px-3 py-1.5 text-[12px] font-medium text-[#09090B] hover:opacity-90 disabled:opacity-50"
                    >
                      {isSubmitting ? "Uploading..." : "Upload & index"}
                    </button>
                  </div>
                </form>
              </Tabs.Content>
            </Tabs.Root>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
