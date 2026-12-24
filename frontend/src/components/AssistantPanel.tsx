import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  History,
  Loader2,
  Plus,
  RotateCcw,
  Send,
} from "lucide-react";
import { useChatHistory, useSendChat } from "../hooks/useRepoLensApi";
import { usePreferences } from "../hooks/usePreferences";
import { extractApiError } from "../lib/api";
import { buildCitationLookup, linkifyCitations } from "../lib/citations";
import { cn, formatDuration, formatRelativeTime } from "../lib/utils";
import type {
  AgentMetadataResponse,
  ChatHistoryItem,
  CitationResponse,
  RetrievalMetadataResponse,
  RetrievalMode,
} from "../types/api";
import { CitationChip } from "./CitationChip";

interface AssistantPanelProps {
  repositoryId: string;
  repositoryName: string;
  repositoryReady: boolean;
  selectedFile: string | null;
  initialSessionId: string | null;
  activeCitation: CitationResponse | null;
  onCitationClick: (citation: CitationResponse) => void;
}

interface DisplayMessage {
  id: string;
  question: string;
  answer: string;
  citations: CitationResponse[];
  retrievedCount: number;
  insufficientContext: boolean;
  modelName: string;
  responseTimeSeconds: number;
  createdAt: string;
}

function fromHistoryItem(item: ChatHistoryItem): DisplayMessage {
  return {
    id: `msg-${item.message_id}`,
    question: item.question,
    answer: item.answer,
    citations: item.citations,
    retrievedCount: item.retrieved_count,
    insufficientContext: item.insufficient_context,
    modelName: item.model_name,
    responseTimeSeconds: item.response_time_seconds,
    createdAt: item.created_at,
  };
}

function CodeBlock({
  className,
  children,
}: {
  className?: string;
  children?: React.ReactNode;
}) {
  const [copied, setCopied] = useState(false);
  const text = String(children ?? "").replace(/\n$/, "");
  const isInline = !className && !text.includes("\n");

  if (isInline) {
    return (
      <code className="rounded-sm border border-border bg-bg px-1 py-0 font-mono text-[11px] text-text">
        {children}
      </code>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    } catch {
      // ignore
    }
  };

  return (
    <div className="group relative my-2 overflow-hidden rounded-sm border border-border bg-bg">
      <button
        type="button"
        onClick={handleCopy}
        aria-label="Copy code block"
        className="absolute right-1.5 top-1.5 rounded-sm border border-border bg-surface p-1 text-text-muted opacity-0 transition-opacity hover:text-text group-hover:opacity-100"
      >
        {copied ? (
          <Check className="h-3 w-3 text-accent" />
        ) : (
          <Copy className="h-3 w-3" />
        )}
      </button>
      <pre className="overflow-x-auto p-2.5 font-mono text-[11px] leading-relaxed text-text">
        <code className={className}>{text}</code>
      </pre>
    </div>
  );
}

export function AssistantPanel({
  repositoryId,
  repositoryName,
  repositoryReady,
  selectedFile,
  initialSessionId,
  activeCitation,
  onCitationClick,
}: AssistantPanelProps) {
  const { preferences } = usePreferences();
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId);
  const [showSessions, setShowSessions] = useState(false);
  const [question, setQuestion] = useState("");
  const [scopeToFile, setScopeToFile] = useState(false);
  const [useGraphExpansion, setUseGraphExpansion] = useState(true);
  const [retrievalMode, setRetrievalMode] = useState<RetrievalMode>(
    preferences.retrievalMode
  );
  const [retrievalByQuestion, setRetrievalByQuestion] = useState<
    Record<string, RetrievalMetadataResponse>
  >({});
  const [agentByQuestion, setAgentByQuestion] = useState<
    Record<string, AgentMetadataResponse>
  >({});
  const [expandedDetails, setExpandedDetails] = useState<Set<string>>(new Set());
  const [expandedAgent, setExpandedAgent] = useState<Set<string>>(new Set());
  const [lastError, setLastError] = useState<string | null>(null);
  const [lastFailedQuestion, setLastFailedQuestion] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const historyQuery = useChatHistory(repositoryId);
  const sendChat = useSendChat();

  useEffect(() => {
    setSessionId(initialSessionId);
    setLastError(null);
    setLastFailedQuestion(null);
  }, [repositoryId, initialSessionId]);

  const allHistory = useMemo(
    () => historyQuery.data?.items ?? [],
    [historyQuery.data?.items]
  );

  const sessions = useMemo(() => {
    const map = new Map<string, { id: string; title: string; updatedAt: string; count: number }>();
    for (const item of allHistory) {
      const existing = map.get(item.session_id);
      if (!existing) {
        map.set(item.session_id, {
          id: item.session_id,
          title: item.question,
          updatedAt: item.created_at,
          count: 1,
        });
      } else {
        existing.count += 1;
      }
    }
    return Array.from(map.values());
  }, [allHistory]);

  const messages = useMemo<DisplayMessage[]>(() => {
    if (!sessionId) return [];
    return allHistory
      .filter((item) => item.session_id === sessionId)
      .slice()
      .reverse()
      .map(fromHistoryItem);
  }, [allHistory, sessionId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, sendChat.isPending]);

  const submitQuestion = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed || !repositoryReady || sendChat.isPending) return;
    setLastError(null);
    setLastFailedQuestion(null);
    try {
      const response = await sendChat.mutateAsync({
        payload: {
          repository_id: repositoryId,
          question: trimmed,
          session_id: sessionId ?? undefined,
          top_k: preferences.topK,
          similarity_threshold: preferences.similarityThreshold,
          file_path: scopeToFile && selectedFile ? selectedFile : undefined,
          retrieval_mode: retrievalMode,
          use_graph_expansion: useGraphExpansion,
        },
      });
      if (response.retrieval) {
        setRetrievalByQuestion((prev) => ({
          ...prev,
          [`msg-${response.message_id}`]: response.retrieval!,
        }));
      }
      if (response.agent) {
        setAgentByQuestion((prev) => ({
          ...prev,
          [`msg-${response.message_id}`]: response.agent!,
        }));
      }
      setSessionId(response.session_id);
      setQuestion("");
      setShowSessions(false);
    } catch (err) {
      setLastError(extractApiError(err));
      setLastFailedQuestion(trimmed);
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitQuestion(question);
    }
  };

  const handleCopyAnswer = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 1200);
    } catch {
      // ignore
    }
  };

  return (
    <div className="flex h-full flex-col bg-bg-secondary">
      {/* Header */}
      <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-border px-3">
        <span className="text-[12px] font-medium text-text">Assistant</span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowSessions((prev) => !prev)}
            title="Previous conversations"
            className={cn(
              "inline-flex items-center gap-1 rounded-sm px-1.5 py-1 text-[11px] transition-colors",
              showSessions
                ? "bg-hover text-text"
                : "text-text-secondary hover:bg-hover/60 hover:text-text"
            )}
          >
            <History className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">History</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setSessionId(null);
              setShowSessions(false);
              setLastError(null);
            }}
            title="New conversation"
            className="inline-flex items-center gap-1 rounded-sm px-1.5 py-1 text-[11px] text-text-secondary hover:bg-hover/60 hover:text-text"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New</span>
          </button>
        </div>
      </div>

      {/* Session switcher drawer */}
      {showSessions ? (
        <div className="flex-1 overflow-y-auto p-2">
          <div className="mb-1.5 px-1 text-[11px] font-medium text-text-muted">
            Conversations for {repositoryName}
          </div>
          {sessions.length === 0 ? (
            <p className="px-1 py-4 text-[12px] text-text-muted">
              No saved conversations yet.
            </p>
          ) : (
            <div className="space-y-1">
              {sessions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => {
                    setSessionId(s.id);
                    setShowSessions(false);
                  }}
                  className={cn(
                    "w-full rounded-sm border px-2.5 py-2 text-left transition-colors",
                    sessionId === s.id
                      ? "border-accent bg-accent-muted"
                      : "border-border bg-surface hover:bg-hover/50"
                  )}
                >
                  <div className="truncate text-[12px] text-text">{s.title}</div>
                  <div className="mt-0.5 flex items-center justify-between text-[10px] text-text-muted">
                    <span>{s.count} message{s.count === 1 ? "" : "s"}</span>
                    <span>{formatRelativeTime(s.updatedAt)}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-3 space-y-4">
          {messages.length === 0 && !sendChat.isPending && (
            <div className="rounded-sm border border-border bg-surface p-3 text-[12px]">
              <p className="font-medium text-text">Ask about {repositoryName}</p>
              <p className="mt-1 text-text-muted">
                Answers are grounded strictly in retrieved repository code and include
                clickable file and line citations.
              </p>
              {!repositoryReady && (
                <p className="mt-2 rounded-sm border border-warning/30 bg-warning/10 px-2 py-1 text-[11px] text-warning">
                  Repository must finish indexing before chat is available.
                </p>
              )}
            </div>
          )}

          {messages.map((msg) => {
            const lookup = buildCitationLookup(msg.citations);
            const linked = linkifyCitations(msg.answer);

            return (
              <div key={msg.id} className="space-y-2.5">
                <div className="rounded-sm border border-border bg-surface px-2.5 py-2 text-[12.5px] text-text">
                  {msg.question}
                </div>

                <div
                  className={cn(
                    "rounded-sm border px-3 py-2.5 text-[12.5px]",
                    msg.insufficientContext
                      ? "border-warning/30 bg-warning/5 text-text-secondary"
                      : "border-border bg-bg text-text"
                  )}
                >
                  <div className="prose-repolens space-y-1.5 leading-relaxed">
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      urlTransform={(url) =>
                        url.startsWith("citation://") ? url : url
                      }
                      components={{
                        code: CodeBlock,
                        p: ({ children }) => <p className="my-1.5">{children}</p>,
                        ul: ({ children }) => (
                          <ul className="my-1.5 list-disc space-y-0.5 pl-4">{children}</ul>
                        ),
                        ol: ({ children }) => (
                          <ol className="my-1.5 list-decimal space-y-0.5 pl-4">{children}</ol>
                        ),
                        a: ({ href, children }) => {
                          if (href && href.startsWith("citation://")) {
                            const cid = href.replace("citation://", "");
                            const target = lookup.get(cid);
                            if (target) {
                              return (
                                <CitationChip
                                  citation={target}
                                  compact
                                  active={
                                    activeCitation?.citation_id === cid &&
                                    activeCitation?.file_path === target.file_path
                                  }
                                  onClick={onCitationClick}
                                />
                              );
                            }
                            return (
                              <span className="font-mono text-[11px] text-text-muted">
                                [{children}]
                              </span>
                            );
                          }
                          return (
                            <a
                              href={href}
                              target="_blank"
                              rel="noreferrer"
                              className="text-accent underline"
                            >
                              {children}
                            </a>
                          );
                        },
                      }}
                    >
                      {linked}
                    </ReactMarkdown>
                  </div>

                  {msg.citations.length > 0 && (
                    <div className="mt-3 space-y-1 border-t border-border pt-2">
                      <div className="text-[10px] font-medium uppercase tracking-wider text-text-muted">
                        Sources
                      </div>
                      {msg.citations.map((c) => (
                        <CitationChip
                          key={`${msg.id}-${c.citation_id}`}
                          citation={c}
                          active={
                            activeCitation?.citation_id === c.citation_id &&
                            activeCitation?.file_path === c.file_path
                          }
                          onClick={onCitationClick}
                        />
                      ))}
                    </div>
                  )}

                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-1.5 font-mono text-[10px] text-text-muted">
                    <span>
                      {msg.retrievedCount} chunk{msg.retrievedCount === 1 ? "" : "s"} ·{" "}
                      {formatDuration(msg.responseTimeSeconds)} · {msg.modelName}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopyAnswer(msg.id, msg.answer)}
                      className="inline-flex items-center gap-1 text-text-muted hover:text-text"
                    >
                      {copiedId === msg.id ? (
                        <Check className="h-3 w-3 text-accent" />
                      ) : (
                        <Copy className="h-3 w-3" />
                      )}
                      <span>Copy</span>
                    </button>
                  </div>

                  {retrievalByQuestion[msg.id] && (() => {
                    const meta = retrievalByQuestion[msg.id];
                    const isOpen = expandedDetails.has(msg.id);
                    return (
                      <div className="mt-1.5 border-t border-border pt-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedDetails((prev) => {
                              const next = new Set(prev);
                              if (next.has(msg.id)) next.delete(msg.id);
                              else next.add(msg.id);
                              return next;
                            })
                          }
                          className="flex items-center gap-1 text-[10px] text-text-muted hover:text-text"
                        >
                          {isOpen ? (
                            <ChevronDown className="h-3 w-3" />
                          ) : (
                            <ChevronRight className="h-3 w-3" />
                          )}
                          <span>Retrieval details ({meta.retrieval_mode})</span>
                        </button>
                        {isOpen && (
                          <div className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 rounded-sm border border-border bg-bg-secondary p-2 font-mono text-[10px] text-text-secondary">
                            <span>Dense: {meta.dense_candidates}</span>
                            <span>BM25: {meta.bm25_candidates}</span>
                            <span>Fused: {meta.fused_candidates}</span>
                            <span>Reranked: {meta.reranked_candidates}</span>
                            <span>Context: {meta.final_context_count}</span>
                            <span>Retr: {meta.retrieval_latency_ms.toFixed(0)}ms</span>
                            <span>Rerank: {meta.reranking_latency_ms.toFixed(0)}ms</span>
                            <span>Gen: {meta.generation_latency_ms.toFixed(0)}ms</span>
                            {meta.graph_expansion_used && (
                              <>
                                <span>Graph nodes: {meta.graph_nodes_explored ?? 0}</span>
                                <span>Graph chunks: +{meta.graph_extra_chunks ?? 0}</span>
                              </>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                  {agentByQuestion[msg.id] && (() => {
                    const agent = agentByQuestion[msg.id];
                    const isOpen = expandedAgent.has(msg.id);
                    return (
                      <div className="mt-1.5 border-t border-border pt-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedAgent((prev) => {
                              const next = new Set(prev);
                              if (next.has(msg.id)) next.delete(msg.id);
                              else next.add(msg.id);
                              return next;
                            })
                          }
                          className="flex items-center gap-1 text-[10px] text-text-muted hover:text-text"
                        >
                          {isOpen ? (
                            <ChevronDown className="h-3 w-3" />
                          ) : (
                            <ChevronRight className="h-3 w-3" />
                          )}
                          <span>
                            Agent activity ({agent.tool_call_count} tool
                            {agent.tool_call_count === 1 ? "" : "s"} · {agent.task_type})
                          </span>
                        </button>
                        {isOpen && (
                          <div className="mt-1.5 space-y-1 rounded-sm border border-border bg-bg-secondary p-2 font-mono text-[10px] text-text-secondary">
                            <div className="flex flex-wrap justify-between gap-2 text-text-muted">
                              <span>Run: {agent.run_id}</span>
                              <span>Stop: {agent.termination_reason}</span>
                            </div>
                            {agent.steps.map((step) => (
                              <div
                                key={`${agent.run_id}-${step.step_index}`}
                                className="flex items-start justify-between gap-2 border-t border-border/60 pt-1"
                              >
                                <div className="min-w-0 flex-1">
                                  <span
                                    className={cn(
                                      "font-medium",
                                      step.status === "ok"
                                        ? "text-accent"
                                        : "text-danger"
                                    )}
                                  >
                                    {step.tool_name}
                                  </span>
                                  {step.summary && (
                                    <div className="truncate text-text-muted">
                                      {step.summary}
                                    </div>
                                  )}
                                  {step.error_message && (
                                    <div className="truncate text-danger">
                                      {step.error_message}
                                    </div>
                                  )}
                                </div>
                                <span className="shrink-0 text-text-muted">
                                  {step.duration_ms.toFixed(0)}ms · {step.evidence_count}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>
              </div>
            );
          })}

          {sendChat.isPending && (
            <div className="flex items-center gap-2 rounded-sm border border-border bg-surface px-3 py-2.5 text-[12px] text-text-secondary">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
              <span>Retrieving code chunks and generating answer...</span>
            </div>
          )}

          {lastError && (
            <div className="rounded-sm border border-danger/30 bg-danger/10 p-2.5 text-[12px] text-danger">
              <div className="flex items-start gap-2">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div>{lastError}</div>
                  {lastFailedQuestion && (
                    <button
                      type="button"
                      onClick={() => void submitQuestion(lastFailedQuestion)}
                      className="mt-1.5 inline-flex items-center gap-1 rounded-sm border border-danger/40 px-2 py-0.5 text-[11px] hover:bg-danger/20"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Retry
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      )}

      {/* Composer */}
      <div className="shrink-0 border-t border-border bg-surface p-2.5">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-0.5 rounded-sm border border-border bg-bg p-0.5">
            {(["semantic", "hybrid", "advanced", "agentic"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setRetrievalMode(mode)}
                className={cn(
                  "rounded-sm px-1.5 py-0.5 text-[10px] capitalize transition-colors",
                  retrievalMode === mode
                    ? "bg-accent-muted font-medium text-accent"
                    : "text-text-muted hover:text-text"
                )}
              >
                {mode}
              </button>
            ))}
          </div>
          <label className="flex cursor-pointer items-center gap-1 text-[10.5px] text-text-muted">
            <input
              type="checkbox"
              checked={useGraphExpansion}
              onChange={(e) => setUseGraphExpansion(e.target.checked)}
              className="accent-emerald-400"
            />
            Graph
          </label>
          {selectedFile && (
            <label className="flex min-w-0 cursor-pointer items-center gap-1 text-[10.5px] text-text-muted">
              <input
                type="checkbox"
                checked={scopeToFile}
                onChange={(e) => setScopeToFile(e.target.checked)}
                className="accent-emerald-400"
              />
              <span className="truncate font-mono">
                {selectedFile.split("/").pop()}
              </span>
            </label>
          )}
        </div>

        <div className="flex items-end gap-1.5 rounded-sm border border-border bg-bg p-1.5 focus-within:border-accent">
          <textarea
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={!repositoryReady || sendChat.isPending}
            placeholder={
              repositoryReady
                ? `Ask about ${repositoryName}... (Enter to send, Shift+Enter newline)`
                : "Repository indexing in progress..."
            }
            aria-label="Ask a question about the repository"
            className="min-h-[40px] flex-1 resize-none bg-transparent px-1 py-0.5 text-[12.5px] text-text placeholder:text-text-muted focus:outline-none disabled:opacity-50"
          />
          <button
            type="button"
            onClick={() => void submitQuestion(question)}
            disabled={!repositoryReady || sendChat.isPending || !question.trim()}
            aria-label="Send question"
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-sm bg-accent text-[#09090B] transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
