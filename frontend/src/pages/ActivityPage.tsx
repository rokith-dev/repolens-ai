import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { useActivityJobs } from "../hooks/useRepoLensApi";
import { cn, formatDuration, formatTimestamp } from "../lib/utils";

const JOB_FILTERS = ["all", "completed", "processing", "pending", "failed"] as const;

export function ActivityPage() {
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const jobsQuery = useActivityJobs(statusFilter);
  const jobs = jobsQuery.data?.items ?? [];

  return (
    <div className="mx-auto max-w-[1150px] px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-text">
            Activity
          </h1>
          <p className="mt-1 text-[12px] text-text-muted">
            Repository import and indexing jobs recorded by the backend.
          </p>
        </div>

        <button
          type="button"
          onClick={() => jobsQuery.refetch()}
          disabled={jobsQuery.isFetching}
          className="inline-flex items-center gap-1.5 rounded-sm border border-border bg-surface px-2.5 py-1.5 text-[12px] text-text-secondary hover:bg-hover hover:text-text"
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", jobsQuery.isFetching && "animate-spin")}
          />
          Refresh
        </button>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-1">
        {JOB_FILTERS.map((st) => (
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

      <div className="mt-3 overflow-x-auto rounded-md border border-border bg-surface">
        {jobsQuery.isLoading ? (
          <div className="p-8 text-center text-[12px] text-text-muted">
            Loading indexing jobs...
          </div>
        ) : jobs.length === 0 ? (
          <div className="p-10 text-center text-[12px] text-text-muted">
            No indexing jobs recorded for this filter.
          </div>
        ) : (
          <table className="w-full min-w-[760px] border-collapse text-left">
            <thead>
              <tr className="border-b border-border bg-bg-secondary text-[11px] font-medium uppercase tracking-wider text-text-muted">
                <th className="px-3.5 py-2">Job</th>
                <th className="px-3 py-2">Repository</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Files</th>
                <th className="px-3 py-2 text-right">Created</th>
                <th className="px-3 py-2 text-right">Indexed</th>
                <th className="px-3 py-2 text-right">Duration</th>
                <th className="px-3.5 py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-[12px]">
              {jobs.map((job) => (
                <tr key={job.id} className="hover:bg-hover/35">
                  <td className="px-3.5 py-2.5 font-mono text-[11px] text-text-muted">
                    #{job.id}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="font-medium text-text">{job.repository_name}</div>
                    <div className="font-mono text-[10.5px] text-text-muted">
                      {job.source_type}
                    </div>
                    {job.error_message && (
                      <div className="mt-1 max-w-[300px] truncate text-[11px] text-danger" title={job.error_message}>
                        {job.error_message}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <StatusBadge status={job.status} />
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-text-secondary">
                    {job.files_loaded}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-text-secondary">
                    {job.chunks_created}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-accent">
                    {job.chunks_indexed}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-text-muted">
                    {formatDuration(job.elapsed_seconds)}
                  </td>
                  <td className="px-3.5 py-2.5 text-text-muted">
                    {formatTimestamp(job.completed_at ?? job.started_at ?? job.created_at)}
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
