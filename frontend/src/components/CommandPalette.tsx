import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Command } from "cmdk";
import {
  Activity,
  Code2,
  FolderGit2,
  MessageSquare,
  Moon,
  Plus,
  Settings,
  Sun,
} from "lucide-react";
import { useRepositories } from "../hooks/useRepoLensApi";
import { useTheme } from "../hooks/useTheme";

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onOpenImport: () => void;
}

export function CommandPalette({
  open,
  onOpenChange,
  onOpenImport,
}: CommandPaletteProps) {
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
  const { data: reposData } = useRepositories();
  const repos = reposData?.items ?? [];

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onOpenChange(!open);
      } else if (event.key === "Escape" && open) {
        onOpenChange(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onOpenChange]);

  const runAction = (action: () => void) => {
    onOpenChange(false);
    action();
  };

  return (
    <Command.Dialog open={open} onOpenChange={onOpenChange} label="Command Palette">
      <Command.Input placeholder="Search pages, repositories, or actions..." />
      <Command.List>
        <Command.Empty>No matching commands found.</Command.Empty>

        <Command.Group heading="Actions">
          <Command.Item onSelect={() => runAction(onOpenImport)}>
            <Plus className="h-3.5 w-3.5 text-accent" />
            <span>Import repository</span>
          </Command.Item>
          <Command.Item onSelect={() => runAction(toggleTheme)}>
            {theme === "dark" ? (
              <Sun className="h-3.5 w-3.5" />
            ) : (
              <Moon className="h-3.5 w-3.5" />
            )}
            <span>Switch to {theme === "dark" ? "light" : "dark"} theme</span>
          </Command.Item>
        </Command.Group>

        <Command.Group heading="Navigation">
          <Command.Item onSelect={() => runAction(() => navigate("/"))}>
            <FolderGit2 className="h-3.5 w-3.5" />
            <span>Repositories</span>
          </Command.Item>
          <Command.Item onSelect={() => runAction(() => navigate("/workspace"))}>
            <Code2 className="h-3.5 w-3.5" />
            <span>Workspace</span>
          </Command.Item>
          <Command.Item onSelect={() => runAction(() => navigate("/sessions"))}>
            <MessageSquare className="h-3.5 w-3.5" />
            <span>Sessions</span>
          </Command.Item>
          <Command.Item onSelect={() => runAction(() => navigate("/activity"))}>
            <Activity className="h-3.5 w-3.5" />
            <span>Activity</span>
          </Command.Item>
          <Command.Item onSelect={() => runAction(() => navigate("/settings"))}>
            <Settings className="h-3.5 w-3.5" />
            <span>Settings</span>
          </Command.Item>
        </Command.Group>

        {repos.length > 0 && (
          <Command.Group heading="Repositories">
            {repos.map((repo) => (
              <Command.Item
                key={repo.id}
                value={`${repo.name} ${repo.id} ${repo.source_url}`}
                onSelect={() =>
                  runAction(() => navigate(`/workspace/${encodeURIComponent(repo.id)}`))
                }
              >
                <Code2 className="h-3.5 w-3.5 text-text-muted" />
                <span className="truncate">{repo.name}</span>
                <span className="ml-auto font-mono text-[10px] text-text-muted">
                  {repo.status}
                </span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
      </Command.List>
    </Command.Dialog>
  );
}
