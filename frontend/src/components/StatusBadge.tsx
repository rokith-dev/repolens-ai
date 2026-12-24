import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import { cn } from "../lib/utils";

interface StatusBadgeProps {
  status: string;
  className?: string;
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const normalized = status.toLowerCase();

  if (normalized === "completed") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-sm border border-accent/25 bg-accent-muted px-2 py-0.5 text-[11px] font-medium text-accent",
          className
        )}
      >
        <CheckCircle2 className="h-3 w-3" />
        completed
      </span>
    );
  }
  if (normalized === "processing") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-sm border border-warning/30 bg-warning/10 px-2 py-0.5 text-[11px] font-medium text-warning",
          className
        )}
      >
        <Loader2 className="h-3 w-3 animate-spin" />
        processing
      </span>
    );
  }
  if (normalized === "failed") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-sm border border-danger/30 bg-danger/10 px-2 py-0.5 text-[11px] font-medium text-danger",
          className
        )}
      >
        <XCircle className="h-3 w-3" />
        failed
      </span>
    );
  }
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-sm border border-border bg-surface-elevated px-2 py-0.5 text-[11px] font-medium text-text-secondary",
        className
      )}
    >
      <Clock className="h-3 w-3" />
      {normalized || "pending"}
    </span>
  );
}
