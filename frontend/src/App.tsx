import { useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { CommandPalette } from "./components/CommandPalette";
import { ImportRepoDialog } from "./components/ImportRepoDialog";
import { ActivityPage } from "./pages/ActivityPage";
import { RepositoriesPage } from "./pages/RepositoriesPage";
import { SessionsPage } from "./pages/SessionsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { WorkspacePage } from "./pages/WorkspacePage";

export function App() {
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);

  return (
    <>
      <AppShell onOpenCommandPalette={() => setPaletteOpen(true)}>
        <Routes>
          <Route
            path="/"
            element={<RepositoriesPage onOpenImport={() => setImportOpen(true)} />}
          />
          <Route
            path="/workspace"
            element={<WorkspacePage onOpenImport={() => setImportOpen(true)} />}
          />
          <Route
            path="/workspace/:repositoryId"
            element={<WorkspacePage onOpenImport={() => setImportOpen(true)} />}
          />
          <Route path="/sessions" element={<SessionsPage />} />
          <Route path="/activity" element={<ActivityPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>

      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        onOpenImport={() => setImportOpen(true)}
      />

      <ImportRepoDialog open={importOpen} onOpenChange={setImportOpen} />
    </>
  );
}
