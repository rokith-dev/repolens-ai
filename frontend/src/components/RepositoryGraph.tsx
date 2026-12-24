import { useMemo, useState } from "react";
import {
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Code2, RefreshCw, Search, X } from "lucide-react";
import {
  useGraphStatus,
  useRebuildGraph,
  useRepositoryGraph,
} from "../hooks/useRepoLensApi";
import { useTheme } from "../hooks/useTheme";
import { extractApiError } from "../lib/api";
import { cn } from "../lib/utils";
import type { GraphNode } from "../types/api";

interface RepositoryGraphProps {
  repositoryId: string;
  onOpenSource: (filePath: string, line?: number) => void;
}

const REL_TYPES = ["ALL", "IMPORTS", "DEFINES", "CONTAINS", "CALLS", "INHERITS", "EXPORTS"] as const;

function nodeStyle(symbolType: string, isExternal: boolean, isDark: boolean) {
  if (isExternal || symbolType === "external") {
    return {
      borderColor: isDark ? "#3f3f46" : "#d4d4d8",
      background: isDark ? "#101012" : "#f4f4f5",
      color: isDark ? "#a1a1aa" : "#52525b",
    };
  }
  if (symbolType === "module") {
    return {
      borderColor: isDark ? "#34d399" : "#059669",
      background: isDark ? "#141416" : "#ffffff",
      color: isDark ? "#fafafa" : "#09090b",
    };
  }
  if (symbolType === "class") {
    return {
      borderColor: isDark ? "#f59e0b" : "#d97706",
      background: isDark ? "#141416" : "#ffffff",
      color: isDark ? "#fafafa" : "#09090b",
    };
  }
  return {
    borderColor: isDark ? "#52525b" : "#a1a1aa",
    background: isDark ? "#18181b" : "#ffffff",
    color: isDark ? "#e4e4e7" : "#18181b",
  };
}

/** Deterministic layered layout grouped by symbol type (no heavy graph layout dependency). */
function computeLayout(nodes: GraphNode[]): Map<string, { x: number; y: number }> {
  const groups: Record<string, GraphNode[]> = {
    module: [],
    class: [],
    function: [],
    external: [],
  };
  for (const n of nodes) {
    if (n.is_external || n.symbol_type === "external") groups.external.push(n);
    else if (n.symbol_type === "module") groups.module.push(n);
    else if (n.symbol_type === "class") groups.class.push(n);
    else groups.function.push(n);
  }

  const pos = new Map<string, { x: number; y: number }>();
  const colOrder = ["module", "class", "function", "external"];
  const colX = [0, 290, 580, 870];

  colOrder.forEach((key, colIdx) => {
    const list = groups[key];
    const perSubCol = Math.max(8, Math.ceil(Math.sqrt(list.length || 1)));
    list.forEach((node, idx) => {
      const subCol = Math.floor(idx / perSubCol);
      const row = idx % perSubCol;
      pos.set(node.id, {
        x: colX[colIdx] + subCol * 220,
        y: row * 68,
      });
    });
  });

  return pos;
}

export function RepositoryGraph({ repositoryId, onOpenSource }: RepositoryGraphProps) {
  const { theme } = useTheme();
  const isDark = theme === "dark";

  const [relType, setRelType] = useState<string>("ALL");
  const [includeExternal, setIncludeExternal] = useState<boolean>(false);
  const [maxNodes, setMaxNodes] = useState<number>(80);
  const [search, setSearch] = useState<string>("");
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);

  const statusQuery = useGraphStatus(repositoryId);
  const rebuildMutation = useRebuildGraph();
  const graphQuery = useRepositoryGraph(
    repositoryId,
    {
      relationship_type: relType === "ALL" ? undefined : relType,
      include_external: includeExternal,
      max_nodes: maxNodes,
    },
    statusQuery.data?.status === "completed"
  );

  const { flowNodes, flowEdges } = useMemo(() => {
    const rawNodes = graphQuery.data?.nodes ?? [];
    const rawEdges = graphQuery.data?.edges ?? [];
    const q = search.trim().toLowerCase();

    const filteredNodes = q
      ? rawNodes.filter(
          (n) =>
            n.name.toLowerCase().includes(q) ||
            n.qualified_name.toLowerCase().includes(q) ||
            n.file_path.toLowerCase().includes(q)
        )
      : rawNodes;

    const visibleIds = new Set(filteredNodes.map((n) => n.id));
    const positions = computeLayout(filteredNodes);

    const nodes: Node[] = filteredNodes.map((n) => ({
      id: n.id,
      position: positions.get(n.id) ?? { x: 0, y: 0 },
      data: {
        label: (
          <div className="min-w-0 text-left">
            <div className="truncate font-mono text-[11px] font-medium">
              {n.name}
            </div>
            <div className="truncate text-[9.5px] opacity-65">
              {n.symbol_type}
            </div>
          </div>
        ),
        raw: n,
      },
      style: {
        width: 190,
        padding: "6px 8px",
        borderRadius: "5px",
        borderWidth: "1px",
        borderStyle: "solid",
        fontSize: "11px",
        ...nodeStyle(n.symbol_type, n.is_external, isDark),
      },
    }));

    const edges: Edge[] = rawEdges
      .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
      .map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: relType === "ALL" ? undefined : e.relationship_type,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 12,
          height: 12,
          color: isDark ? "#52525b" : "#a1a1aa",
        },
        style: {
          stroke:
            e.relationship_type === "CALLS"
              ? isDark
                ? "#34d399"
                : "#059669"
              : e.relationship_type === "INHERITS"
                ? isDark
                  ? "#f59e0b"
                  : "#d97706"
                : isDark
                  ? "#3f3f46"
                  : "#cbd5e1",
          strokeWidth: 1.2,
        },
      }));

    return { flowNodes: nodes, flowEdges: edges };
  }, [graphQuery.data, search, relType, isDark]);

  const gStatus = statusQuery.data?.status;

  return (
    <div className="flex h-full flex-col bg-bg">
      {/* Compact graph toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface px-3 py-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3 w-3 -translate-y-1/2 text-text-muted" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search nodes..."
              className="w-[150px] rounded-sm border border-border bg-bg py-1 pl-6 pr-2 text-[11px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter relationship type"
            value={relType}
            onChange={(e) => setRelType(e.target.value)}
            className="rounded-sm border border-border bg-bg px-2 py-1 text-[11px] text-text focus:border-accent focus:outline-none"
          >
            {REL_TYPES.map((rt) => (
              <option key={rt} value={rt}>
                {rt}
              </option>
            ))}
          </select>

          <select
            aria-label="Maximum nodes"
            value={maxNodes}
            onChange={(e) => setMaxNodes(Number(e.target.value))}
            className="rounded-sm border border-border bg-bg px-2 py-1 text-[11px] text-text focus:border-accent focus:outline-none"
          >
            <option value={40}>40 nodes</option>
            <option value={80}>80 nodes</option>
            <option value={120}>120 nodes</option>
          </select>

          <label className="flex cursor-pointer items-center gap-1 text-[11px] text-text-secondary">
            <input
              type="checkbox"
              checked={includeExternal}
              onChange={(e) => setIncludeExternal(e.target.checked)}
              className="accent-emerald-400"
            />
            External
          </label>
        </div>

        <div className="flex items-center gap-2">
          {statusQuery.data && gStatus === "completed" && (
            <span className="hidden font-mono text-[10.5px] text-text-muted xl:inline">
              {statusQuery.data.symbols_count} symbols ·{" "}
              {statusQuery.data.relationships_count} edges
              {graphQuery.data?.truncated ? " (subgraph)" : ""}
            </span>
          )}
          <button
            type="button"
            onClick={() => rebuildMutation.mutate(repositoryId)}
            disabled={rebuildMutation.isPending}
            className="inline-flex items-center gap-1 rounded-sm border border-border px-2 py-1 text-[11px] text-text-secondary hover:bg-hover hover:text-text disabled:opacity-50"
          >
            <RefreshCw
              className={cn("h-3 w-3", rebuildMutation.isPending && "animate-spin")}
            />
            Rebuild
          </button>
        </div>
      </div>

      {/* Canvas or status */}
      <div className="relative min-h-0 flex-1">
        {gStatus === "unavailable" || gStatus === "not_indexed" ? (
          <div className="flex h-full flex-col items-center justify-center px-6 text-center">
            <p className="text-[13px] font-medium text-text">
              Code graph unavailable
            </p>
            <p className="mt-1 max-w-[360px] text-[12px] text-text-muted">
              {statusQuery.data?.error_message ??
                "No source snapshot is indexed for this repository yet. Click Rebuild if a snapshot exists, or re-index the repository."}
            </p>
          </div>
        ) : gStatus === "processing" || gStatus === "pending" ? (
          <div className="flex h-full items-center justify-center text-[12px] text-text-muted">
            Analyzing repository symbols and dependencies...
          </div>
        ) : graphQuery.isError ? (
          <div className="flex h-full items-center justify-center p-6 text-[12px] text-danger">
            {extractApiError(graphQuery.error)}
          </div>
        ) : (
          <>
            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              fitView
              onNodeClick={(_evt, node) => {
                const raw = (node.data as { raw?: GraphNode })?.raw;
                if (raw) setSelectedNode(raw);
              }}
              colorMode={isDark ? "dark" : "light"}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={20} size={1} color={isDark ? "#27272a" : "#e4e4e7"} />
              <Controls showInteractive={false} />
            </ReactFlow>

            {selectedNode && (
              <div className="absolute right-3 top-3 z-10 w-[260px] rounded-md border border-border bg-surface p-3 text-[12px]">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate font-mono font-medium text-text">
                      {selectedNode.qualified_name}
                    </div>
                    <div className="text-[10.5px] uppercase tracking-wider text-text-muted">
                      {selectedNode.symbol_type}
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label="Close node details"
                    onClick={() => setSelectedNode(null)}
                    className="rounded-sm p-0.5 text-text-muted hover:bg-hover hover:text-text"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>

                {selectedNode.signature && (
                  <pre className="mt-2 overflow-x-auto rounded-sm border border-border bg-bg p-1.5 font-mono text-[10px] text-text-secondary">
                    {selectedNode.signature}
                  </pre>
                )}

                {selectedNode.file_path && (
                  <div className="mt-2 font-mono text-[10.5px] text-text-muted">
                    {selectedNode.file_path}:{selectedNode.start_line}-{selectedNode.end_line}
                  </div>
                )}

                {!selectedNode.is_external && selectedNode.file_path && (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenSource(selectedNode.file_path, selectedNode.start_line)
                    }
                    className="mt-2.5 inline-flex w-full items-center justify-center gap-1.5 rounded-sm bg-accent px-2.5 py-1 text-[11px] font-medium text-[#09090B] hover:opacity-90"
                  >
                    <Code2 className="h-3 w-3" />
                    Open in editor
                  </button>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
