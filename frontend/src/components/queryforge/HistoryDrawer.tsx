import React, { useEffect, useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../ui/dialog";
import { historyService } from "../../services/history";
import { useAuth } from "../../hooks/use-auth";
import type { HistoryDetailResponse, HistoryItemSummary } from "../../types/api";
import { Clock, Trash2, ArrowRight, Loader2, Database, AlertCircle, Sparkles } from "lucide-react";
import { toast } from "sonner";

interface HistoryDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSelectHistory: (detail: HistoryDetailResponse) => void;
  onOpenAuth: () => void;
}

export function HistoryDrawer({
  open,
  onOpenChange,
  onSelectHistory,
  onOpenAuth,
}: HistoryDrawerProps) {
  const { isAuthenticated, user } = useAuth();
  const [history, setHistory] = useState<HistoryItemSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [loadingDetailId, setLoadingDetailId] = useState<number | null>(null);

  const fetchHistory = async () => {
    if (!isAuthenticated) return;
    setLoading(true);
    try {
      const res = await historyService.getHistory({ limit: 50 });
      setHistory(res.items || []);
    } catch (err: any) {
      toast.error(err.message || "Failed to load history");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && isAuthenticated) {
      fetchHistory();
    }
  }, [open, isAuthenticated]);

  const handleDelete = async (e: React.MouseEvent, id: number) => {
    e.stopPropagation();
    setDeletingId(id);
    try {
      await historyService.deleteHistory(id);
      toast.success("History item deleted");
      setHistory((prev) => prev.filter((item) => item.id !== id));
    } catch (err: any) {
      toast.error(err.message || "Failed to delete history item");
    } finally {
      setDeletingId(null);
    }
  };

  const handleSelect = async (item: HistoryItemSummary) => {
    setLoadingDetailId(item.id);
    try {
      const detail = await historyService.getHistoryDetail(item.id);
      onSelectHistory(detail);
      onOpenChange(false);
      toast.success("Loaded query from history");
    } catch (err: any) {
      toast.error(err.message || "Failed to load history detail");
    } finally {
      setLoadingDetailId(null);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl border-border bg-popover/95 p-6 backdrop-blur-xl max-h-[85vh] flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-xl font-semibold tracking-tight">
            <Clock className="size-5 text-primary" />
            Query Optimization History
          </DialogTitle>
          <DialogDescription className="text-xs text-muted-foreground">
            {isAuthenticated
              ? `Saved query optimization runs for ${user?.email}`
              : "Sign in to access your persistent query optimization audit log."}
          </DialogDescription>
        </DialogHeader>

        {!isAuthenticated ? (
          <div className="my-8 flex flex-col items-center justify-center text-center">
            <div className="flex size-12 items-center justify-center rounded-2xl border border-border bg-secondary/50 text-muted-foreground">
              <AlertCircle className="size-6 text-amber" />
            </div>
            <h4 className="mt-4 text-sm font-medium">Authentication Required</h4>
            <p className="mt-1 max-w-sm text-xs text-muted-foreground">
              Anonymous optimizations are not saved permanently. Sign in to your account to retain query history across sessions.
            </p>
            <button
              onClick={() => {
                onOpenChange(false);
                onOpenAuth();
              }}
              className="mt-5 inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-medium text-primary-foreground hover:opacity-90 transition-opacity"
            >
              Sign In / Register
            </button>
          </div>
        ) : loading ? (
          <div className="flex flex-1 items-center justify-center py-16">
            <Loader2 className="size-6 animate-spin text-primary" />
          </div>
        ) : history.length === 0 ? (
          <div className="my-8 flex flex-col items-center justify-center text-center">
            <div className="flex size-12 items-center justify-center rounded-2xl border border-border bg-secondary/50 text-muted-foreground">
              <Sparkles className="size-6 text-primary" />
            </div>
            <h4 className="mt-4 text-sm font-medium">No History Runs Yet</h4>
            <p className="mt-1 max-w-sm text-xs text-muted-foreground">
              Run an optimization while logged in to build your historical query audit trail.
            </p>
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto pr-1 divide-y divide-border mt-2">
            {history.map((item) => (
              <div
                key={item.id}
                onClick={() => handleSelect(item)}
                className="group flex items-center justify-between p-3.5 transition-colors hover:bg-secondary/40 cursor-pointer rounded-lg my-1"
              >
                <div className="min-w-0 flex-1 pr-4">
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center gap-1 rounded bg-secondary px-2 py-0.5 font-mono text-[10px] text-muted-foreground uppercase">
                      <Database className="size-2.5" />
                      {item.dialect}
                    </span>
                    <span className="rounded bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary">
                      {item.status}
                    </span>
                    {item.issues_count > 0 && (
                      <span className="text-[10px] text-amber">
                        {item.issues_count} issue{item.issues_count > 1 ? "s" : ""}
                      </span>
                    )}
                    <span className="text-[10px] text-muted-foreground/60 ml-auto">
                      {new Date(item.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-1.5 font-mono text-xs text-foreground/90 truncate">
                    {item.query_text}
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={(e) => handleDelete(e, item.id)}
                    disabled={deletingId === item.id}
                    className="flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-destructive/10 hover:text-destructive transition-colors"
                    title="Delete item"
                  >
                    {deletingId === item.id ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : (
                      <Trash2 className="size-3.5" />
                    )}
                  </button>
                  <span className="flex size-8 items-center justify-center rounded-lg text-muted-foreground group-hover:text-primary transition-colors">
                    {loadingDetailId === item.id ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : (
                      <ArrowRight className="size-3.5" />
                    )}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
