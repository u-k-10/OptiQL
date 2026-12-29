import { Link } from "@tanstack/react-router";
import { Moon, Sun, Clock, User, LogOut, Activity, LogIn } from "lucide-react";
import { useTheme } from "@/hooks/use-theme";
import { useAuth } from "@/hooks/use-auth";
import { useHealth } from "@/hooks/use-health";
import { Logo } from "./Logo";

interface TopNavProps {
  onOpenHistory: () => void;
  onOpenAuth: () => void;
}

export function TopNav({ onOpenHistory, onOpenAuth }: TopNavProps) {
  const { theme, toggle } = useTheme();
  const { user, isAuthenticated, logout } = useAuth();
  const { status: healthStatus } = useHealth();

  const healthColor = {
    healthy: "bg-emerald text-emerald border-emerald/30 bg-emerald/10",
    degraded: "bg-amber text-amber border-amber/30 bg-amber/10",
    offline: "bg-destructive text-destructive border-destructive/30 bg-destructive/10",
    checking: "bg-muted-foreground text-muted-foreground border-border bg-secondary/50",
  }[healthStatus];

  const healthDot = {
    healthy: "bg-emerald",
    degraded: "bg-amber",
    offline: "bg-destructive",
    checking: "bg-muted-foreground",
  }[healthStatus];

  return (
    <header className="sticky top-0 z-50 border-b border-border bg-background/80 backdrop-blur-xl">
      <div className="mx-auto flex h-14 w-full max-w-7xl items-center justify-between gap-4 px-5 lg:px-8">
        <div className="flex items-center gap-6">
          <Link to="/" className="opacity-95 transition-opacity hover:opacity-100">
            <Logo />
          </Link>

          <span
            className={`hidden sm:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${healthColor}`}
          >
            <span className={`size-1.5 rounded-full ${healthDot} animate-pulse`} />
            <span className="capitalize">{healthStatus} API</span>
          </span>
        </div>

        <nav className="hidden md:flex items-center gap-6 text-sm text-muted-foreground">
          <a href="#workspace" className="transition-colors hover:text-foreground">
            Workspace
          </a>
          <a href="#results" className="transition-colors hover:text-foreground">
            Results
          </a>
          <a href="#plan-analyzer" className="transition-colors hover:text-foreground">
            Plan Diagnostics
          </a>
          <a href="#explanation" className="transition-colors hover:text-foreground">
            AI Insights
          </a>
        </nav>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenHistory}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-secondary/40 px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
          >
            <Clock className="size-3.5" />
            <span>History</span>
          </button>

          {isAuthenticated ? (
            <div className="flex items-center gap-2">
              <span className="hidden sm:inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                <User className="size-3.5 text-primary" />
                <span className="max-w-[120px] truncate">{user?.email}</span>
              </span>
              <button
                type="button"
                onClick={logout}
                title="Sign out"
                className="flex size-8 items-center justify-center rounded-lg border border-border text-muted-foreground transition-colors hover:border-destructive/50 hover:text-destructive"
              >
                <LogOut className="size-3.5" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={onOpenAuth}
              className="inline-flex items-center gap-1.5 rounded-lg bg-secondary px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-secondary/80"
            >
              <LogIn className="size-3.5" />
              <span>Sign In</span>
            </button>
          )}

          <button
            onClick={toggle}
            aria-label="Toggle theme"
            className="flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
          >
            {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
          </button>
        </div>
      </div>
    </header>
  );
}
