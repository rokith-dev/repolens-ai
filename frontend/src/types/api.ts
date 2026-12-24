export type RepositoryStatus = "pending" | "processing" | "completed" | "failed";

export interface HealthResponse {
  status: string;
  app_name: string;
  database_connected: boolean;
  qdrant_connected: boolean;
}

export interface GitHubRepositoryRequest {
  url: string;
  name?: string;
}

export interface RepositoryResponse {
  id: string;
  name: string;
  source_type: "github" | "zip" | string;
  source_url: string;
  status: RepositoryStatus | string;
  files_loaded: number;
  files_skipped_sensitive: number;
  chunks_created: number;
  chunks_indexed: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface RepositoryListResponse {
  items: RepositoryResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface IndexingJobResponse {
  id: number;
  repository_id: string;
  status: RepositoryStatus | string;
  files_loaded: number;
  chunks_created: number;
  chunks_indexed: number;
  elapsed_seconds: number | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface RepositoryStatusResponse {
  repository_id: string;
  status: RepositoryStatus | string;
  error_message: string | null;
  latest_job: IndexingJobResponse | null;
}

export interface RepositoryFilesResponse {
  repository_id: string;
  total: number;
  limit: number;
  offset: number;
  files: string[];
}

export interface RepositoryFileContentResponse {
  repository_id: string;
  file_path: string;
  language: string;
  content: string;
  size_bytes: number;
  line_count: number;
}

export interface DeleteRepositoryResponse {
  repository_id: string;
  deleted_from_mysql: boolean;
  deleted_from_qdrant: boolean;
  warning: string | null;
}

export interface ActivityJobItem {
  id: number;
  repository_id: string;
  repository_name: string;
  source_type: string;
  status: RepositoryStatus | string;
  files_loaded: number;
  chunks_created: number;
  chunks_indexed: number;
  elapsed_seconds: number | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ActivityJobListResponse {
  items: ActivityJobItem[];
  total: number;
  limit: number;
  offset: number;
}

export type RetrievalMode = "semantic" | "hybrid" | "advanced" | "agentic";

export interface AgentStepResponse {
  step_index: number;
  tool_name: string;
  status: string;
  duration_ms: number;
  evidence_count: number;
  summary: string;
  error_message: string | null;
}

export interface AgentMetadataResponse {
  run_id: string;
  task_type: string;
  termination_reason: string;
  iteration_count: number;
  tool_call_count: number;
  steps: AgentStepResponse[];
}

export interface CitationResponse {
  citation_id: string;
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string | null;
  language: string;
  score: number;
  snippet: string;
  dense_score?: number | null;
  bm25_score?: number | null;
  rrf_score?: number | null;
  rerank_score?: number | null;
}

export interface RetrievalMetadataResponse {
  retrieval_mode: RetrievalMode | string;
  dense_candidates: number;
  bm25_candidates: number;
  fused_candidates: number;
  reranked_candidates: number;
  final_context_count: number;
  used_reranker: boolean;
  is_overview: boolean;
  rewritten_queries?: string[] | null;
  retrieval_latency_ms: number;
  reranking_latency_ms: number;
  generation_latency_ms: number;
  graph_expansion_used?: boolean;
  graph_nodes_explored?: number;
  graph_related_symbols?: string[] | null;
  graph_extra_chunks?: number;
  graph_latency_ms?: number;
}

export interface GraphNode {
  id: string;
  name: string;
  qualified_name: string;
  symbol_type: string;
  file_path: string;
  language: string;
  start_line: number;
  end_line: number;
  signature: string | null;
  is_external: boolean;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  relationship_type: string;
  resolution_status: string;
  source_file: string;
  source_line: number;
  is_external: boolean;
}

export interface RepositoryGraphResponse {
  repository_id: string;
  status: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  total_graph_nodes: number;
  total_graph_edges: number;
  truncated: boolean;
}

export interface GraphStatusResponse {
  repository_id: string;
  status: string;
  symbols_count: number;
  relationships_count: number;
  files_analyzed: number;
  external_deps_count: number;
  circular_deps_count: number;
  supported_languages: Record<string, number>;
  error_message: string | null;
  indexed_at: string | null;
}

export interface SymbolItem {
  id: string;
  repository_id: string;
  file_path: string;
  symbol_name: string;
  qualified_name: string;
  symbol_type: string;
  language: string;
  start_line: number;
  end_line: number;
  parent_symbol: string | null;
  signature: string | null;
  decorators: string[];
  bases: string[];
  is_exported: boolean;
}

export interface SymbolListResponse {
  repository_id: string;
  total: number;
  limit: number;
  offset: number;
  items: SymbolItem[];
}

export interface ChatRequest {
  repository_id: string;
  question: string;
  session_id?: string | null;
  top_k?: number;
  similarity_threshold?: number;
  language?: string | null;
  file_path?: string | null;
  retrieval_mode?: RetrievalMode;
  use_graph_expansion?: boolean;
}

export interface ChatResponse {
  message_id: number;
  session_id: string;
  repository_id: string;
  question: string;
  answer: string;
  citations: CitationResponse[];
  invalid_citation_ids: string[];
  retrieved_count: number;
  insufficient_context: boolean;
  model_name: string;
  response_time_seconds: number;
  created_at: string;
  retrieval?: RetrievalMetadataResponse | null;
  agent?: AgentMetadataResponse | null;
}

export interface ChatHistoryItem {
  message_id: number;
  session_id: string;
  repository_id: string;
  question: string;
  answer: string;
  citations: CitationResponse[];
  retrieved_count: number;
  insufficient_context: boolean;
  model_name: string;
  response_time_seconds: number;
  created_at: string;
}

export interface ChatHistoryResponse {
  items: ChatHistoryItem[];
  total: number;
  limit: number;
  offset: number;
}
