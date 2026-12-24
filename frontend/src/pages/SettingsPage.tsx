import { CheckCircle2, Moon, RefreshCw, Sun, XCircle } from "lucide-react";
import { useHealth } from "../hooks/useRepoLensApi";
import { usePreferences } from "../hooks/usePreferences";
import { useTheme } from "../hooks/useTheme";
import { API_BASE_URL } from "../lib/api";
import { cn } from "../lib/utils";

export function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const { preferences, updatePreferences, resetPreferences } = usePreferences();
  const healthQuery = useHealth();

  return (
    <div className="mx-auto max-w-[760px] space-y-6 px-4 py-6 sm:px-6">
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight text-text">
          Settings
        </h1>
        <p className="mt-1 text-[12px] text-text-muted">
          Appearance, retrieval defaults, and backend connectivity.
        </p>
      </div>

      {/* Appearance */}
      <section className="rounded-md border border-border bg-surface p-4">
        <h2 className="text-[13px] font-semibold text-text">Appearance</h2>
        <p className="mt-0.5 text-[12px] text-text-muted">
          Select the interface theme. Saved locally in your browser.
        </p>
        <div className="mt-3 flex items-center gap-2">
          <button
            type="button"
            onClick={() => setTheme("dark")}
            className={cn(
              "inline-flex items-center gap-2 rounded-sm border px-3 py-1.5 text-[12px] transition-colors",
              theme === "dark"
                ? "border-accent bg-accent-muted font-medium text-accent"
                : "border-border bg-bg-secondary text-text-secondary hover:text-text"
            )}
          >
            <Moon className="h-3.5 w-3.5" />
            Obsidian Dark
          </button>
          <button
            type="button"
            onClick={() => setTheme("light")}
            className={cn(
              "inline-flex items-center gap-2 rounded-sm border px-3 py-1.5 text-[12px] transition-colors",
              theme === "light"
                ? "border-accent bg-accent-muted font-medium text-accent"
                : "border-border bg-bg-secondary text-text-secondary hover:text-text"
            )}
          >
            <Sun className="h-3.5 w-3.5" />
            Light
          </button>
        </div>
      </section>

      {/* Backend status */}
      <section className="rounded-md border border-border bg-surface p-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-[13px] font-semibold text-text">Backend status</h2>
            <p className="mt-0.5 font-mono text-[11px] text-text-muted">
              {API_BASE_URL}
            </p>
          </div>
          <button
            type="button"
            onClick={() => healthQuery.refetch()}
            className="inline-flex items-center gap-1.5 rounded-sm border border-border px-2.5 py-1 text-[11px] text-text-secondary hover:bg-hover hover:text-text"
          >
            <RefreshCw
              className={cn("h-3 w-3", healthQuery.isFetching && "animate-spin")}
            />
            Check
          </button>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
          {[
            {
              label: "FastAPI Server",
              ok: Boolean(healthQuery.data) && !healthQuery.isError,
            },
            {
              label: "MySQL Database",
              ok: Boolean(healthQuery.data?.database_connected),
            },
            {
              label: "Qdrant Vector Store",
              ok: Boolean(healthQuery.data?.qdrant_connected),
            },
          ].map((item) => (
            <div
              key={item.label}
              className="flex items-center justify-between rounded-sm border border-border bg-bg-secondary px-3 py-2 text-[12px]"
            >
              <span className="text-text-secondary">{item.label}</span>
              {item.ok ? (
                <CheckCircle2 className="h-3.5 w-3.5 text-accent" />
              ) : (
                <XCircle className="h-3.5 w-3.5 text-danger" />
              )}
            </div>
          ))}
        </div>
      </section>

      {/* Retrieval defaults */}
      <section className="rounded-md border border-border bg-surface p-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[13px] font-semibold text-text">Retrieval defaults</h2>
            <p className="mt-0.5 text-[12px] text-text-muted">
              Passed to <span className="font-mono">POST /chat</span> on every question.
            </p>
          </div>
          <button
            type="button"
            onClick={resetPreferences}
            className="text-[11px] text-text-muted hover:text-text"
          >
            Reset defaults
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label
              htmlFor="pref-retrieval-mode"
              className="mb-1.5 block text-[12px] text-text-secondary"
            >
              Default retrieval mode
            </label>
            <div id="pref-retrieval-mode" className="flex flex-wrap gap-1.5">
              {(["semantic", "hybrid", "advanced", "agentic"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => updatePreferences({ retrievalMode: mode })}
                  className={cn(
                    "rounded-sm border px-2.5 py-1 text-[12px] capitalize transition-colors",
                    preferences.retrievalMode === mode
                      ? "border-accent bg-accent-muted font-medium text-accent"
                      : "border-border bg-bg-secondary text-text-secondary hover:text-text"
                  )}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label
              htmlFor="pref-top-k"
              className="mb-1 flex justify-between text-[12px] text-text-secondary"
            >
              <span>Top-K chunks</span>
              <span className="font-mono text-text">{preferences.topK}</span>
            </label>
            <input
              id="pref-top-k"
              type="range"
              min={1}
              max={20}
              step={1}
              value={preferences.topK}
              onChange={(e) => updatePreferences({ topK: Number(e.target.value) })}
              className="w-full accent-emerald-400"
            />
          </div>

          <div>
            <label
              htmlFor="pref-threshold"
              className="mb-1 flex justify-between text-[12px] text-text-secondary"
            >
              <span>Similarity threshold</span>
              <span className="font-mono text-text">
                {preferences.similarityThreshold.toFixed(2)}
              </span>
            </label>
            <input
              id="pref-threshold"
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={preferences.similarityThreshold}
              onChange={(e) =>
                updatePreferences({ similarityThreshold: Number(e.target.value) })
              }
              className="w-full accent-emerald-400"
            />
          </div>
        </div>
      </section>

      {/* Workspace layout preferences */}
      <section className="rounded-md border border-border bg-surface p-4">
        <h2 className="text-[13px] font-semibold text-text">Workspace layout</h2>
        <div className="mt-3 space-y-2 text-[12px]">
          <label className="flex cursor-pointer items-center gap-2 text-text-secondary">
            <input
              type="checkbox"
              checked={preferences.showExplorerByDefault}
              onChange={(e) =>
                updatePreferences({ showExplorerByDefault: e.target.checked })
              }
              className="accent-emerald-400"
            />
            Show repository explorer panel by default
          </label>
          <label className="flex cursor-pointer items-center gap-2 text-text-secondary">
            <input
              type="checkbox"
              checked={preferences.showAssistantByDefault}
              onChange={(e) =>
                updatePreferences({ showAssistantByDefault: e.target.checked })
              }
              className="accent-emerald-400"
            />
            Show AI assistant panel by default
          </label>
        </div>
      </section>
    </div>
  );
}
