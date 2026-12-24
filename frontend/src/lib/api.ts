import axios, { AxiosError } from "axios";
import type {
  ActivityJobListResponse,
  ChatHistoryResponse,
  ChatRequest,
  ChatResponse,
  DeleteRepositoryResponse,
  GitHubRepositoryRequest,
  GraphStatusResponse,
  HealthResponse,
  RepositoryFileContentResponse,
  RepositoryFilesResponse,
  RepositoryGraphResponse,
  RepositoryListResponse,
  RepositoryResponse,
  RepositoryStatusResponse,
  SymbolListResponse,
} from "../types/api";

export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "http://127.0.0.1:8000";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30_000,
  headers: {
    "Content-Type": "application/json",
  },
});

export function extractApiError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<{ detail?: string }>;
    const detail = axiosErr.response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (axiosErr.code === "ECONNABORTED") {
      return "Request timed out. Please try again.";
    }
    if (!axiosErr.response) {
      return "Unable to reach the RepoLens backend. Verify the server is running.";
    }
    return `Request failed (${axiosErr.response.status}).`;
  }
  if (error instanceof Error) return error.message;
  return "An unexpected error occurred.";
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>("/health", {
    signal,
    timeout: 8_000,
  });
  return data;
}

export async function fetchRepositories(
  limit = 100,
  offset = 0,
  signal?: AbortSignal
): Promise<RepositoryListResponse> {
  const { data } = await apiClient.get<RepositoryListResponse>("/repositories", {
    params: { limit, offset },
    signal,
  });
  return data;
}

export async function fetchRepository(
  repositoryId: string,
  signal?: AbortSignal
): Promise<RepositoryResponse> {
  const { data } = await apiClient.get<RepositoryResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}`,
    { signal }
  );
  return data;
}

export async function fetchRepositoryStatus(
  repositoryId: string,
  signal?: AbortSignal
): Promise<RepositoryStatusResponse> {
  const { data } = await apiClient.get<RepositoryStatusResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/status`,
    { signal }
  );
  return data;
}

export async function fetchRepositoryFiles(
  repositoryId: string,
  limit = 500,
  offset = 0,
  signal?: AbortSignal
): Promise<RepositoryFilesResponse> {
  const { data } = await apiClient.get<RepositoryFilesResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/files`,
    { params: { limit, offset }, signal }
  );
  return data;
}

export async function fetchRepositoryFileContent(
  repositoryId: string,
  filePath: string,
  signal?: AbortSignal
): Promise<RepositoryFileContentResponse> {
  const { data } = await apiClient.get<RepositoryFileContentResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/files/content`,
    { params: { path: filePath }, signal }
  );
  return data;
}

export async function importGitHubRepository(
  payload: GitHubRepositoryRequest
): Promise<RepositoryResponse> {
  const { data } = await apiClient.post<RepositoryResponse>(
    "/repositories/github",
    payload
  );
  return data;
}

export async function uploadZipRepository(
  file: File,
  name?: string,
  onUploadProgress?: (percent: number) => void
): Promise<RepositoryResponse> {
  const formData = new FormData();
  formData.append("file", file);
  if (name && name.trim()) {
    formData.append("name", name.trim());
  }
  const { data } = await apiClient.post<RepositoryResponse>(
    "/repositories/upload",
    formData,
    {
      headers: { "Content-Type": "multipart/form-data" },
      timeout: 120_000,
      onUploadProgress: (evt) => {
        if (onUploadProgress && evt.total && evt.total > 0) {
          onUploadProgress(Math.round((evt.loaded / evt.total) * 100));
        }
      },
    }
  );
  return data;
}

export async function deleteRepository(
  repositoryId: string
): Promise<DeleteRepositoryResponse> {
  const { data } = await apiClient.delete<DeleteRepositoryResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}`
  );
  return data;
}

export async function fetchActivityJobs(
  params?: { status?: string; repository_id?: string; limit?: number; offset?: number },
  signal?: AbortSignal
): Promise<ActivityJobListResponse> {
  const { data } = await apiClient.get<ActivityJobListResponse>("/jobs", {
    params,
    signal,
  });
  return data;
}

export async function sendChatQuestion(
  payload: ChatRequest,
  signal?: AbortSignal
): Promise<ChatResponse> {
  const { data } = await apiClient.post<ChatResponse>("/chat", payload, {
    signal,
    timeout: 90_000,
  });
  return data;
}

export async function fetchChatHistory(
  params?: {
    repository_id?: string;
    session_id?: string;
    limit?: number;
    offset?: number;
  },
  signal?: AbortSignal
): Promise<ChatHistoryResponse> {
  const { data } = await apiClient.get<ChatHistoryResponse>("/chat/history", {
    params,
    signal,
  });
  return data;
}

export async function fetchGraphStatus(
  repositoryId: string,
  signal?: AbortSignal
): Promise<GraphStatusResponse> {
  const { data } = await apiClient.get<GraphStatusResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/graph/status`,
    { signal }
  );
  return data;
}

export async function rebuildRepositoryGraph(
  repositoryId: string
): Promise<GraphStatusResponse> {
  const { data } = await apiClient.post<GraphStatusResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/graph/rebuild`
  );
  return data;
}

export async function fetchRepositoryGraph(
  repositoryId: string,
  params?: {
    focus_symbol_id?: string;
    relationship_type?: string;
    language?: string;
    include_external?: boolean;
    depth?: number;
    max_nodes?: number;
  },
  signal?: AbortSignal
): Promise<RepositoryGraphResponse> {
  const { data } = await apiClient.get<RepositoryGraphResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/graph`,
    { params, signal }
  );
  return data;
}

export async function fetchRepositorySymbols(
  repositoryId: string,
  params?: { q?: string; file_path?: string; symbol_type?: string; limit?: number },
  signal?: AbortSignal
): Promise<SymbolListResponse> {
  const { data } = await apiClient.get<SymbolListResponse>(
    `/repositories/${encodeURIComponent(repositoryId)}/symbols`,
    { params, signal }
  );
  return data;
}
