import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const normalized = iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return "—";

  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSec < 10) return "just now";
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay}d ago`;
  return date.toLocaleDateString();
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  const normalized = iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "—";
  if (seconds < 1) return `${Math.round(seconds * 1000)}ms`;
  return `${seconds.toFixed(2)}s`;
}

export function formatSourceLabel(sourceUrl: string): string {
  if (sourceUrl.startsWith("https://github.com/")) {
    return sourceUrl.replace("https://github.com/", "").replace(/\.git$/, "");
  }
  if (sourceUrl.startsWith("upload://")) {
    return sourceUrl.replace("upload://", "");
  }
  return sourceUrl;
}

export function monacoLanguageFromPath(filePath: string, hint?: string): string {
  if (hint) {
    const map: Record<string, string> = {
      python: "python",
      javascript: "javascript",
      typescript: "typescript",
      json: "json",
      yaml: "yaml",
      markdown: "markdown",
      html: "html",
      css: "css",
      scss: "scss",
      sql: "sql",
      shell: "shell",
      powershell: "powershell",
      go: "go",
      rust: "rust",
      java: "java",
      kotlin: "kotlin",
      c: "c",
      cpp: "cpp",
      csharp: "csharp",
      ruby: "ruby",
      php: "php",
      xml: "xml",
      toml: "ini",
      ini: "ini",
      dockerfile: "dockerfile",
    };
    if (map[hint.toLowerCase()]) return map[hint.toLowerCase()];
  }

  const ext = filePath.split(".").pop()?.toLowerCase() ?? "";
  const byExt: Record<string, string> = {
    py: "python",
    pyi: "python",
    js: "javascript",
    jsx: "javascript",
    mjs: "javascript",
    ts: "typescript",
    tsx: "typescript",
    json: "json",
    yml: "yaml",
    yaml: "yaml",
    md: "markdown",
    html: "html",
    css: "css",
    scss: "scss",
    sql: "sql",
    sh: "shell",
    ps1: "powershell",
    go: "go",
    rs: "rust",
    java: "java",
    kt: "kotlin",
    c: "c",
    h: "c",
    cpp: "cpp",
    hpp: "cpp",
    cs: "csharp",
    rb: "ruby",
    php: "php",
    xml: "xml",
    toml: "ini",
    ini: "ini",
    cfg: "ini",
    txt: "plaintext",
  };
  return byExt[ext] ?? "plaintext";
}

export function isValidGitHubUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return false;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:") return false;
    const host = parsed.hostname.toLowerCase();
    if (host !== "github.com" && host !== "www.github.com") return false;
    const parts = parsed.pathname.split("/").filter(Boolean);
    return parts.length === 2 && !parsed.search && !parsed.hash;
  } catch {
    return false;
  }
}
