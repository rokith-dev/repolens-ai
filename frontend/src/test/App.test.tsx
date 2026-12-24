import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { parseCitationSegments, linkifyCitations } from "../lib/citations";
import { buildFileTree, filterFilePaths } from "../lib/fileTree";
import { isValidGitHubUrl, monacoLanguageFromPath } from "../lib/utils";
import { ThemeProvider } from "../hooks/useTheme";
import { PreferencesProvider } from "../hooks/usePreferences";
import { SettingsPage } from "../pages/SettingsPage";
import { RepositoriesPage } from "../pages/RepositoriesPage";
import * as api from "../lib/api";

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    fetchHealth: vi.fn(),
    fetchRepositories: vi.fn(),
    deleteRepository: vi.fn(),
  };
});

function renderWithProviders(ui: React.ReactElement, initialRoute = "/") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <PreferencesProvider>
          <MemoryRouter
            initialEntries={[initialRoute]}
            future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
          >
            {ui}
          </MemoryRouter>
        </PreferencesProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

describe("citations utility", () => {
  it("parses both ASCII and fullwidth citation tags", () => {
    const segs = parseCitationSegments("See [C1] and also 【C3】.");
    expect(segs).toEqual([
      { type: "text", value: "See " },
      { type: "citation", id: "C1" },
      { type: "text", value: " and also " },
      { type: "citation", id: "C3" },
      { type: "text", value: "." },
    ]);
  });

  it("linkifies citation tags safely", () => {
    expect(linkifyCitations("Check [C1] and 【C2】")).toBe(
      "Check [C1](citation://C1) and [C2](citation://C2)"
    );
  });
});

describe("fileTree utility", () => {
  it("builds sorted directory-first tree and filters paths", () => {
    const paths = ["README.md", "src/utils.py", "src/main.py"];
    const tree = buildFileTree(paths);
    expect(tree.map((n) => n.name)).toEqual(["src", "README.md"]);
    expect(tree[0].children.map((c) => c.name)).toEqual(["main.py", "utils.py"]);
    expect(filterFilePaths(paths, "utils")).toEqual(["src/utils.py"]);
  });
});

describe("url & language helpers", () => {
  it("validates public GitHub HTTPS URLs", () => {
    expect(isValidGitHubUrl("https://github.com/pallets/itsdangerous")).toBe(true);
    expect(isValidGitHubUrl("http://github.com/pallets/itsdangerous")).toBe(false);
    expect(isValidGitHubUrl("https://gitlab.com/a/b")).toBe(false);
    expect(isValidGitHubUrl("https://github.com/only-owner")).toBe(false);
  });

  it("maps file extensions to Monaco languages", () => {
    expect(monacoLanguageFromPath("src/app.py")).toBe("python");
    expect(monacoLanguageFromPath("web/App.tsx")).toBe("typescript");
    expect(monacoLanguageFromPath("unknown.xyz")).toBe("plaintext");
  });
});

describe("RepositoriesPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders repository rows, real totals, and filters by search", async () => {
    vi.mocked(api.fetchRepositories).mockResolvedValue({
      total: 2,
      limit: 100,
      offset: 0,
      items: [
        {
          id: "itsdangerous-demo-1b499d9f",
          name: "itsdangerous",
          source_type: "github",
          source_url: "https://github.com/pallets/itsdangerous.git",
          status: "completed",
          files_loaded: 12,
          files_skipped_sensitive: 0,
          chunks_created: 48,
          chunks_indexed: 48,
          error_message: null,
          created_at: "2026-12-24T08:00:00",
          updated_at: "2026-12-24T08:05:00",
        },
        {
          id: "failed-repo-1",
          name: "broken-repo",
          source_type: "zip",
          source_url: "upload://broken.zip",
          status: "failed",
          files_loaded: 0,
          files_skipped_sensitive: 0,
          chunks_created: 0,
          chunks_indexed: 0,
          error_message: "Corrupted archive",
          created_at: "2026-12-24T07:00:00",
          updated_at: "2026-12-24T07:01:00",
        },
      ],
    });

    const onOpenImport = vi.fn();
    renderWithProviders(<RepositoriesPage onOpenImport={onOpenImport} />);

    expect(await screen.findByText("itsdangerous")).toBeInTheDocument();
    expect(screen.getByText("broken-repo")).toBeInTheDocument();
    expect(screen.getByText("2 repositories")).toBeInTheDocument();
    expect(screen.getByText("12 indexed files")).toBeInTheDocument();
    expect(screen.getByText("48 indexed chunks")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Filter repositories"), {
      target: { value: "itsdangerous" },
    });
    expect(screen.getByText("itsdangerous")).toBeInTheDocument();
    expect(screen.queryByText("broken-repo")).not.toBeInTheDocument();
  });
});

describe("SettingsPage", () => {
  it("switches theme and persists to localStorage", async () => {
    vi.mocked(api.fetchHealth).mockResolvedValue({
      status: "ok",
      app_name: "RepoLens AI",
      database_connected: true,
      qdrant_connected: true,
    });

    renderWithProviders(<SettingsPage />, "/settings");
    fireEvent.click(screen.getByRole("button", { name: "Light" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem("repolens_theme_v1")).toBe("light");

    fireEvent.click(screen.getByRole("button", { name: "Obsidian Dark" }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });
});
