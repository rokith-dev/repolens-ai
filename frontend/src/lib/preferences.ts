import type { RetrievalMode } from "../types/api";

export type ThemeMode = "dark" | "light";

export interface AppPreferences {
  topK: number;
  similarityThreshold: number;
  retrievalMode: RetrievalMode;
  showExplorerByDefault: boolean;
  showAssistantByDefault: boolean;
}

const PREFS_KEY = "repolens_preferences_v1";
const THEME_KEY = "repolens_theme_v1";

export const DEFAULT_PREFERENCES: AppPreferences = {
  topK: 5,
  similarityThreshold: 0.25,
  retrievalMode: "hybrid",
  showExplorerByDefault: true,
  showAssistantByDefault: true,
};

export function loadTheme(): ThemeMode {
  try {
    const raw = localStorage.getItem(THEME_KEY);
    if (raw === "light" || raw === "dark") return raw;
  } catch {
    // ignore storage errors
  }
  return "dark";
}

export function saveTheme(theme: ThemeMode): void {
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // ignore storage errors
  }
}

export function loadPreferences(): AppPreferences {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (!raw) return DEFAULT_PREFERENCES;
    const parsed = JSON.parse(raw) as Partial<AppPreferences>;
    return {
      topK: typeof parsed.topK === "number" && parsed.topK >= 1 && parsed.topK <= 20 ? parsed.topK : 5,
      similarityThreshold:
        typeof parsed.similarityThreshold === "number" &&
        parsed.similarityThreshold >= 0 &&
        parsed.similarityThreshold <= 1
          ? parsed.similarityThreshold
          : 0.25,
      retrievalMode:
        parsed.retrievalMode === "semantic" ||
        parsed.retrievalMode === "hybrid" ||
        parsed.retrievalMode === "advanced" ||
        parsed.retrievalMode === "agentic"
          ? parsed.retrievalMode
          : "hybrid",
      showExplorerByDefault:
        typeof parsed.showExplorerByDefault === "boolean"
          ? parsed.showExplorerByDefault
          : true,
      showAssistantByDefault:
        typeof parsed.showAssistantByDefault === "boolean"
          ? parsed.showAssistantByDefault
          : true,
    };
  } catch {
    return DEFAULT_PREFERENCES;
  }
}

export function savePreferences(prefs: AppPreferences): void {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage errors
  }
}
