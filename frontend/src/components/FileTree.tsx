import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FileCode,
  FileJson,
  FileText,
  Folder,
  FolderOpen,
  Search,
} from "lucide-react";
import { buildFileTree, filterFilePaths, type FileTreeNode } from "../lib/fileTree";
import { cn } from "../lib/utils";

interface FileTreeProps {
  files: string[];
  selectedPath: string | null;
  onSelectFile: (filePath: string) => void;
  isLoading?: boolean;
}

function fileIcon(name: string) {
  const lower = name.toLowerCase();
  if (lower.endsWith(".json") || lower.endsWith(".yaml") || lower.endsWith(".yml") || lower.endsWith(".toml")) {
    return <FileJson className="h-3.5 w-3.5 shrink-0 text-warning/80" />;
  }
  if (lower.endsWith(".md") || lower.endsWith(".rst") || lower.endsWith(".txt")) {
    return <FileText className="h-3.5 w-3.5 shrink-0 text-text-muted" />;
  }
  return <FileCode className="h-3.5 w-3.5 shrink-0 text-accent/80" />;
}

function TreeBranch({
  node,
  depth,
  selectedPath,
  expandedDirs,
  onToggleDir,
  onSelectFile,
}: {
  node: FileTreeNode;
  depth: number;
  selectedPath: string | null;
  expandedDirs: Set<string>;
  onToggleDir: (path: string) => void;
  onSelectFile: (path: string) => void;
}) {
  const isExpanded = expandedDirs.has(node.path);
  const paddingLeft = 8 + depth * 12;

  if (node.type === "dir") {
    return (
      <div>
        <button
          type="button"
          onClick={() => onToggleDir(node.path)}
          style={{ paddingLeft }}
          className="flex w-full items-center gap-1.5 py-1 pr-2 text-left text-[12px] text-text-secondary transition-colors hover:bg-hover/60 hover:text-text"
        >
          {isExpanded ? (
            <ChevronDown className="h-3 w-3 shrink-0 text-text-muted" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0 text-text-muted" />
          )}
          {isExpanded ? (
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-text-muted" />
          ) : (
            <Folder className="h-3.5 w-3.5 shrink-0 text-text-muted" />
          )}
          <span className="truncate">{node.name}</span>
        </button>
        {isExpanded &&
          node.children.map((child) => (
            <TreeBranch
              key={child.path}
              node={child}
              depth={depth + 1}
              selectedPath={selectedPath}
              expandedDirs={expandedDirs}
              onToggleDir={onToggleDir}
              onSelectFile={onSelectFile}
            />
          ))}
      </div>
    );
  }

  const isSelected = selectedPath === node.path;
  return (
    <button
      type="button"
      onClick={() => onSelectFile(node.path)}
      style={{ paddingLeft: paddingLeft + 14 }}
      className={cn(
        "flex w-full items-center gap-1.5 py-1 pr-2 text-left font-mono text-[11.5px] transition-colors",
        isSelected
          ? "bg-accent-muted text-accent"
          : "text-text-secondary hover:bg-hover/60 hover:text-text"
      )}
    >
      {fileIcon(node.name)}
      <span className="truncate">{node.name}</span>
    </button>
  );
}

export function FileTree({
  files,
  selectedPath,
  onSelectFile,
  isLoading,
}: FileTreeProps) {
  const [search, setSearch] = useState("");
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => {
    const initial = new Set<string>();
    for (const f of files) {
      const firstDir = f.split("/")[0];
      if (f.includes("/") && firstDir) initial.add(firstDir);
    }
    return initial;
  });

  const filtered = useMemo(() => filterFilePaths(files, search), [files, search]);
  const tree = useMemo(() => buildFileTree(filtered), [filtered]);

  const effectiveExpanded = useMemo(() => {
    if (!search.trim()) return expandedDirs;
    const allDirs = new Set<string>();
    for (const path of filtered) {
      const parts = path.split("/");
      let acc = "";
      for (let i = 0; i < parts.length - 1; i++) {
        acc = acc ? `${acc}/${parts[i]}` : parts[i];
        allDirs.add(acc);
      }
    }
    return allDirs;
  }, [search, filtered, expandedDirs]);

  const handleToggleDir = (dirPath: string) => {
    setExpandedDirs((prev) => {
      const next = new Set(prev);
      if (next.has(dirPath)) next.delete(dirPath);
      else next.add(dirPath);
      return next;
    });
  };

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-border p-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 h-3 w-3 -translate-y-1/2 text-text-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter files..."
            aria-label="Filter repository files"
            className="w-full rounded-sm border border-border bg-bg px-2 py-1 pl-6 text-[11.5px] text-text placeholder:text-text-muted focus:border-accent focus:outline-none"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto py-1">
        {isLoading ? (
          <div className="p-3 text-[11.5px] text-text-muted">Loading file tree...</div>
        ) : tree.length === 0 ? (
          <div className="p-3 text-[11.5px] text-text-muted">
            {search ? "No matching files." : "No indexed files found."}
          </div>
        ) : (
          tree.map((node) => (
            <TreeBranch
              key={node.path}
              node={node}
              depth={0}
              selectedPath={selectedPath}
              expandedDirs={effectiveExpanded}
              onToggleDir={handleToggleDir}
              onSelectFile={onSelectFile}
            />
          ))
        )}
      </div>
    </div>
  );
}
