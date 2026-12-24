import { cn } from "../lib/utils";
import type { CitationResponse } from "../types/api";

interface CitationChipProps {
  citation: CitationResponse;
  active?: boolean;
  onClick: (citation: CitationResponse) => void;
  compact?: boolean;
}

export function CitationChip({ citation, active, onClick, compact }: CitationChipProps) {
  const shortName = citation.file_path.split("/").pop() ?? citation.file_path;
  if (compact) {
    return (
      <button
        type="button"
        onClick={() => onClick(citation)}
        title={`${citation.file_path}:${citation.start_line}-${citation.end_line} (similarity ${citation.score.toFixed(3)})`}
        className={cn(
          "mx-0.5 inline-flex items-center rounded-sm border px-1 py-0 font-mono text-[10px] font-medium leading-4 transition-colors",
          active
            ? "border-accent bg-accent-muted text-accent"
            : "border-accent/35 bg-accent-muted/60 text-accent hover:border-accent"
        )}
      >
        {citation.citation_id}
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={() => onClick(citation)}
      className={cn(
        "group flex w-full items-center justify-between gap-2 rounded-sm border px-2.5 py-1.5 text-left transition-colors",
        active
          ? "border-accent bg-accent-muted text-text"
          : "border-border bg-bg-secondary hover:border-accent/50 hover:bg-surface-elevated"
      )}
    >
      <div className="min-w-0 flex items-center gap-2">
        <span className="shrink-0 rounded-sm border border-accent/35 bg-accent-muted px-1.5 py-0.5 font-mono text-[10px] font-medium text-accent">
          {citation.citation_id}
        </span>
        <div className="min-w-0">
          <div className="truncate font-mono text-[11px] text-text">
            {shortName}
            <span className="text-text-muted">
              :{citation.start_line}-{citation.end_line}
            </span>
          </div>
          <div className="truncate text-[10px] text-text-muted">
            {citation.symbol_name ? `${citation.symbol_name} · ` : ""}
            {citation.file_path}
          </div>
        </div>
      </div>
      <span
        className="shrink-0 font-mono text-[10px] text-text-muted"
        title="Retrieval cosine similarity"
      >
        sim {citation.score.toFixed(2)}
      </span>
    </button>
  );
}
