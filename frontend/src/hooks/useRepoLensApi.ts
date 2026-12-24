import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteRepository,
  fetchActivityJobs,
  fetchChatHistory,
  fetchHealth,
  fetchRepositories,
  fetchRepository,
  fetchRepositoryFileContent,
  fetchRepositoryFiles,
  fetchRepositoryStatus,
  importGitHubRepository,
  sendChatQuestion,
  uploadZipRepository,
} from "../lib/api";
import type { ChatRequest, GitHubRepositoryRequest } from "../types/api";

export const queryKeys = {
  health: ["health"] as const,
  repositories: ["repositories"] as const,
  repository: (id: string) => ["repository", id] as const,
  repositoryStatus: (id: string) => ["repository-status", id] as const,
  repositoryFiles: (id: string) => ["repository-files", id] as const,
  fileContent: (id: string, path: string) => ["file-content", id, path] as const,
  jobs: (status?: string) => ["jobs", status ?? "all"] as const,
  chatHistory: (repoId?: string, sessionId?: string) =>
    ["chat-history", repoId ?? "all", sessionId ?? "all"] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => fetchHealth(signal),
    refetchInterval: 30_000,
    retry: 1,
  });
}

export function useRepositories() {
  return useQuery({
    queryKey: queryKeys.repositories,
    queryFn: ({ signal }) => fetchRepositories(100, 0, signal),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasActive = items.some(
        (repo) => repo.status === "pending" || repo.status === "processing"
      );
      return hasActive ? 2500 : false;
    },
  });
}

export function useRepository(repositoryId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.repository(repositoryId ?? ""),
    queryFn: ({ signal }) => fetchRepository(repositoryId!, signal),
    enabled: Boolean(repositoryId),
  });
}

export function useRepositoryStatus(
  repositoryId: string | null,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.repositoryStatus(repositoryId ?? ""),
    queryFn: ({ signal }) => fetchRepositoryStatus(repositoryId!, signal),
    enabled: Boolean(repositoryId) && enabled,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (!status || status === "pending" || status === "processing") {
        return 2000;
      }
      return false;
    },
  });
}

export function useRepositoryFiles(repositoryId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.repositoryFiles(repositoryId ?? ""),
    queryFn: ({ signal }) => fetchRepositoryFiles(repositoryId!, 500, 0, signal),
    enabled: Boolean(repositoryId),
  });
}

export function useRepositoryFileContent(
  repositoryId: string | undefined,
  filePath: string | null
) {
  return useQuery({
    queryKey: queryKeys.fileContent(repositoryId ?? "", filePath ?? ""),
    queryFn: ({ signal }) =>
      fetchRepositoryFileContent(repositoryId!, filePath!, signal),
    enabled: Boolean(repositoryId) && Boolean(filePath),
    retry: false,
    staleTime: 60_000,
  });
}

export function useImportGitHub() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: GitHubRepositoryRequest) => importGitHubRepository(payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.repositories });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useUploadZip() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      file,
      name,
      onUploadProgress,
    }: {
      file: File;
      name?: string;
      onUploadProgress?: (percent: number) => void;
    }) => uploadZipRepository(file, name, onUploadProgress),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.repositories });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

export function useDeleteRepository() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (repositoryId: string) => deleteRepository(repositoryId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.repositories });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["chat-history"] });
    },
  });
}

export function useActivityJobs(status?: string) {
  return useQuery({
    queryKey: queryKeys.jobs(status),
    queryFn: ({ signal }) =>
      fetchActivityJobs({ status: status && status !== "all" ? status : undefined, limit: 100 }, signal),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasActive = items.some(
        (job) => job.status === "pending" || job.status === "processing"
      );
      return hasActive ? 2500 : false;
    },
  });
}

export function useChatHistory(repositoryId?: string, sessionId?: string) {
  return useQuery({
    queryKey: queryKeys.chatHistory(repositoryId, sessionId),
    queryFn: ({ signal }) =>
      fetchChatHistory(
        {
          repository_id: repositoryId || undefined,
          session_id: sessionId || undefined,
          limit: 100,
        },
        signal
      ),
  });
}

export function useSendChat() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      payload,
      signal,
    }: {
      payload: ChatRequest;
      signal?: AbortSignal;
    }) => sendChatQuestion(payload, signal),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({
        queryKey: ["chat-history"],
      });
      qc.invalidateQueries({
        queryKey: queryKeys.chatHistory(variables.payload.repository_id),
      });
    },
  });
}
