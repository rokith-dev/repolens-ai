import { useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Code2,
  FolderGit2,
  Menu,
  MessageSquare,
  Moon,
  Search,
  Settings,
  Sun,
  X,
} from "lucide-react";
import { useHealth } from "../hooks/useRepoLensApi";
import { useTheme } from "../hooks/useTheme";
import { cn } from "../lib/utils";
import { BrandLogo } from "./BrandLogo";

interface AppShellProps {
  children: ReactNode;
  onOpenCommandPalette: () => void;
}

const NAV_ITEMS = [
  { to: "/", label: "Repositories", icon: FolderGit2, end: true },
  { to: "/workspace", label: "Workspace", icon: Code2, end: false },
  { to: "/sessions", label: "Sessions", icon: MessageSquare, end: false },
  { to: "/activity", label: "Activity", icon: Activity, end: false },
  { to: "/settings", label: "Settings", icon: Settings, end: false },
];

function useBreadcrumbs(): { label: string; to?: string }[] {
  const location = useLocation();
  const parts = location.pathname.split("/").filter(Boolean);
  if (parts.length === 0) return [{ label: "Repositories" }];
  if (parts[0] === "workspace") {
    return parts[1]
      ? [
          { label: "Workspace", to: "/workspace" },
          { label: decodeURIComponent(parts[1]) },
        ]
      : [{ label: "Workspace" }];
  }
  const map: Record<string, string> = {
    sessions: "Sessions",
    activity: "Activity",
    settings: "Settings",
  };
  return [{ label: map[parts[0]] ?? parts[0] }];
}

export function AppShell({ children, onOpenCommandPalette }: AppShellProps) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const { theme, toggleTheme } = useTheme();
  const healthQuery = useHealth();
  const navigate = useNavigate();
  const breadcrumbs = useBreadcrumbs();

  const healthStatus = healthQuery.isLoading
    ? "checking"
    : healthQuery.isError
      ? "offline"
      : healthQuery.data?.status === "ok"
        ? "connected"
        : "degraded";

  const healthDotClass =
    healthStatus === "connected"
      ? "bg-accent"
      : healthStatus === "degraded"
        ? "bg-warning"
        : healthStatus === "offline"
          ? "bg-danger"
          : "bg-text-muted";

  const healthTitle =
    healthStatus === "connected"
      ? "Backend, MySQL, and Qdrant connected"
      : healthStatus === "degraded"
        ? `Backend degraded (MySQL: ${healthQuery.data?.database_connected ? "ok" : "down"}, Qdrant: ${healthQuery.data?.qdrant_connected ? "ok" : "down"})`
        : healthStatus === "offline"
          ? "Backend unreachable"
          : "Checking backend connectivity";

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-bg text-text">
      {/* Desktop compact left navigation rail */}
      <aside
        aria-label="Primary navigation"
        className="hidden md:flex md:w-[196px] md:shrink-0 md:flex-col border-r border-border bg-bg-secondary"
      >
        <div className="flex h-11 items-center border-b border-border px-3.5">
          <button
            type="button"
            onClick={() => navigate("/")}
            className="flex items-center focus-visible:outline-none"
          >
            <BrandLogo />
          </button>
        </div>

        <nav className="flex-1 space-y-0.5 p-2">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-2 rounded-sm px-2.5 py-1.5 text-[13px] transition-colors",
                  isActive
                    ? "bg-surface-elevated font-medium text-text"
                    : "text-text-secondary hover:bg-hover/60 hover:text-text"
                )
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    className={cn(
                      "h-3.5 w-3.5 shrink-0",
                      isActive ? "text-accent" : "text-text-muted"
                    )}
                  />
                  <span>{label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-border p-2.5">
          <div
            className="flex items-center gap-2 rounded-sm px-2 py-1 text-[11px] text-text-secondary"
            title={healthTitle}
          >
            <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", healthDotClass)} />
            <span className="truncate capitalize">{healthStatus}</span>
          </div>
          <p className="mt-1 px-2 text-[10px] text-text-muted">
            Your codebase, understood.
          </p>
        </div>
      </aside>

      {/* Mobile navigation drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileNavOpen(false)}
          />
          <aside className="relative z-10 flex w-[220px] flex-col border-r border-border bg-bg-secondary">
            <div className="flex h-11 items-center justify-between border-b border-border px-3">
              <BrandLogo />
              <button
                type="button"
                aria-label="Close navigation menu"
                onClick={() => setMobileNavOpen(false)}
                className="rounded-sm p-1 text-text-muted hover:bg-hover hover:text-text"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav className="flex-1 space-y-0.5 p-2">
              {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  onClick={() => setMobileNavOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2 rounded-sm px-2.5 py-2 text-[13px]",
                      isActive
                        ? "bg-surface-elevated font-medium text-text"
                        : "text-text-secondary hover:bg-hover/60 hover:text-text"
                    )
                  }
                >
                  <Icon className="h-4 w-4" />
                  <span>{label}</span>
                </NavLink>
              ))}
            </nav>
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-border bg-bg-secondary px-3">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileNavOpen(true)}
              className="rounded-sm p-1 text-text-secondary hover:bg-hover hover:text-text md:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[12px]">
              {breadcrumbs.map((crumb, idx) => (
                <span key={`${crumb.label}-${idx}`} className="flex min-w-0 items-center gap-1.5">
                  {idx > 0 && <span className="text-text-muted">/</span>}
                  {crumb.to ? (
                    <button
                      type="button"
                      onClick={() => navigate(crumb.to!)}
                      className="text-text-secondary hover:text-text"
                    >
                      {crumb.label}
                    </button>
                  ) : (
                    <span className="truncate font-medium text-text">{crumb.label}</span>
                  )}
                </span>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onOpenCommandPalette}
              aria-label="Open command palette"
              className="inline-flex items-center gap-2 rounded-sm border border-border bg-surface px-2.5 py-1 text-[11px] text-text-muted transition-colors hover:border-text-muted hover:text-text"
            >
              <Search className="h-3 w-3" />
              <span className="hidden sm:inline">Search</span>
              <kbd className="hidden rounded-sm border border-border bg-bg px-1 font-mono text-[10px] sm:inline">
                Ctrl K
              </kbd>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              className="rounded-sm border border-border bg-surface p-1.5 text-text-secondary transition-colors hover:bg-hover hover:text-text"
            >
              {theme === "dark" ? (
                <Sun className="h-3.5 w-3.5" />
              ) : (
                <Moon className="h-3.5 w-3.5" />
              )}
            </button>

            <button
              type="button"
              onClick={() => navigate("/settings")}
              aria-label="Open settings"
              className="hidden rounded-sm border border-border bg-surface p-1.5 text-text-secondary transition-colors hover:bg-hover hover:text-text sm:inline-flex"
            >
              <Settings className="h-3.5 w-3.5" />
            </button>
          </div>
        </header>

        <main className="min-h-0 flex-1 overflow-auto bg-bg">{children}</main>
      </div>
    </div>
  );
}
