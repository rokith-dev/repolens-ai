import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, MessageSquare, Search } from "lucide-react";
import { useChatHistory, useRepositories } from "../hooks/useRepoLensApi";
import { formatDuration, formatRelativeTime } from "../lib/utils";

export function SessionsPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [repoFilter, setRepoFilter] = useState("");

  const reposQuery = useRepositories();
  const historyQuery = useChatHistory(repoFilter || undefined);

  const repoNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const r of reposQuery.data?.items ?? []) {
      map.set(r.id, r.name);
    }
    return map;
  }, [reposQuery.data?.items]);

  const sessions = useMemo(() => {
    const map = new Map<
      string,
      {
        sessionId: string;
        repositoryId: string;
        repositoryName: string;
        preview: string;
        messageCount: number;
        totalCitations: number;
        avgResponseTime: number;
        lastAt: string;
      }
    >();

    for (const item of historyQuery.data?.items ?? []) {
      const existing = map.get(item.session_id);
      if (!existing) {
        map.set(item.session_id, {
          sessionId: item.session_id,
          repositoryId: item.repository_id,
          repositoryName: repoNameMap.get(item.repository_id) ?? item.repository_id,
          preview: item.question,
          messageCount: 1,
          totalCitations: item.citations.length,
          avgResponseTime: item.response_time_seconds,
          lastAt: item.created_at,
        });
      } else {
        existing.avgResponseTime =
          (existing.avgResponseTime * existing.messageCount + item.response_time_seconds) /
          (existing.messageCount + 1);
        existing.messageCount += 1;
        existing.totalCitations += item.citations.length;
      }
    }

    const q = search.trim().toLowerCase();
    return Array.from(map.values()).filter((s) => {
      if (!q) return true;
      return (
        s.preview.toLowerCase().includes(q) ||
        s.repositoryName.toLowerCase().includes(q) ||
        s.sessionId.toLowerCase().includes(q)
      );
    });
  }, [historyQuery.data?.items, repoNameMap, search]);

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-6 sm:px-6">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight text-text">
          Sessions
        </h1>
        <p className="mt-1 text-[12px] text-text-muted">
          Persisted repository conversations stored in MySQL.
        </p>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-[280px]">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-text-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search conversations..."
            aria-label="Search conversations"
            className="w-full rounded-sm border border-border bg-surface py-1.5 pl-8 pr-2.5 text-[12px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
          />
        </div>

        <select
          aria-label="Filter by repository"
          value={repoFilter}
          onChange={(e) => setRepoFilter(e.target.value)}
          className="rounded-sm border border-border bg-surface px-2.5 py-1.5 text-[12px] text-text focus:border-accent focus:outline-none"
        >
          <option value="">All repositories</option>
          {(reposQuery.data?.items ?? []).map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
      </div>

      <div className="mt-3 overflow-x-auto rounded-md border border-border bg-surface">
        {historyQuery.isLoading ? (
          <div className="p-8 text-center text-[12px] text-text-muted">
            Loading chat sessions...
          </div>
        ) : sessions.length === 0 ? (
          <div className="p-10 text-center">
            <MessageSquare className="mx-auto mb-2 h-6 w-6 text-text-muted/60" />
            <p className="text-[13px] font-medium text-text">No sessions yet</p>
            <p className="mt-1 text-[12px] text-text-muted">
              Ask a question inside any repository workspace to start a conversation.
            </p>
          </div>
        ) : (
          <table className="w-full min-w-[640px] border-collapse text-left">
            <thead>
              <tr className="border-b border-border bg-bg-secondary text-[11px] font-medium uppercase tracking-wider text-text-muted">
                <th className="px-3.5 py-2">Conversation</th>
                <th className="px-3 py-2">Repository</th>
                <th className="px-3 py-2 text-right">Messages</th>
                <th className="px-3 py-2 text-right">Citations</th>
                <th className="px-3 py-2 text-right">Avg latency</th>
                <th className="px-3 py-2">Updated</th>
                <th className="px-3.5 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-[12.5px]">
              {sessions.map((session) => (
                <tr key={session.sessionId} className="hover:bg-hover/35">
                  <td className="max-w-[320px] truncate px-3.5 py-2.5 text-text">
                    {session.preview}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11.5px] text-text-secondary">
                    {session.repositoryName}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-text-secondary">
                    {session.messageCount}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[12px] text-accent">
                    {session.totalCitations}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[11.5px] text-text-muted">
                    {formatDuration(session.avgResponseTime)}
                  </td>
                  <td className="px-3 py-2.5 text-[12px] text-text-muted">
                    {formatRelativeTime(session.lastAt)}
                  </td>
                  <td className="px-3.5 py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() =>
                        navigate(
                          `/workspace/${encodeURIComponent(session.repositoryId)}?session=${encodeURIComponent(session.sessionId)}`
                        )
                      }
                      className="inline-flex items-center gap-1 rounded-sm border border-border bg-bg-secondary px-2 py-1 text-[11px] text-text-secondary hover:border-accent/50 hover:text-text"
                    >
                      Open
                      <ArrowRight className="h-3 w-3" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
