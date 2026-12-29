import { Check, Copy, Download, Sparkles, CheckCircle2, TrendingUp, Layers } from "lucide-react";
import { useState } from "react";
import { CodeBlock } from "./CodeBlock";
import { GlassPanel, PanelHeader } from "./GlassPanel";
import { toast } from "sonner";
import { OptimizationCandidate, PlanCostComparison } from "@/types/api";

interface OptimizedQueryPanelProps {
  originalQuery?: string;
  formattedQuery?: string | null;
  rewrittenQuery?: string | null;
  optimizedQuery?: string | null;
  status?: string;
  confidence?: string | null;
  planComparison?: PlanCostComparison | null;
  candidates?: OptimizationCandidate[];
  selectedCandidateId?: string | null;
}

export function OptimizedQueryPanel({
  originalQuery = "",
  formattedQuery,
  rewrittenQuery,
  optimizedQuery,
  status = "analyzed",
  confidence,
  planComparison,
  candidates = [],
  selectedCandidateId,
}: OptimizedQueryPanelProps) {
  const [copied, setCopied] = useState(false);
  const [activeTab, setActiveTab] = useState<"optimized" | "rewritten" | "formatted" | "original">("optimized");

  const queryToDisplay =
    activeTab === "optimized"
      ? (optimizedQuery || originalQuery)
      : activeTab === "rewritten"
      ? (rewrittenQuery || originalQuery)
      : activeTab === "formatted"
      ? (formattedQuery || originalQuery)
      : originalQuery;

  const isRewritten = !!optimizedQuery && optimizedQuery.trim() !== originalQuery.trim();
  const costReduction = planComparison?.cost_reduction_percent || 0.0;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(queryToDisplay);
      setCopied(true);
      toast.success("SQL copied to clipboard");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Failed to copy SQL");
      setCopied(false);
    }
  };

  const download = () => {
    const blob = new Blob([queryToDisplay], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `optiql-${activeTab}-query.sql`;
    a.click();
    URL.revokeObjectURL(url);
    toast.success("SQL downloaded");
  };

  return (
    <GlassPanel hover>
      <PanelHeader
        icon={<Sparkles className="size-4" />}
        title="SQL Transformation & Optimization Studio"
        description={
          activeTab === "formatted"
            ? "Presentation formatting (keyword casing, indentation, clause alignment)"
            : activeTab === "rewritten"
            ? "Safe structural rewrite (single IN, boolean/OR deduplication, explicit joins)"
            : isRewritten
            ? "Evidence-driven candidate evaluation & AST rewrite"
            : "Original query analyzed · No AST rewriting required"
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            {costReduction > 0 && activeTab === "optimized" && (
              <div className="inline-flex items-center gap-1.5 rounded-lg border border-emerald/30 bg-emerald/10 px-2.5 py-1 font-mono text-xs font-semibold text-emerald">
                <TrendingUp className="size-3.5" />
                <span>
                  {planComparison?.evaluation_mode === "DATABASE_EVIDENCE"
                    ? "PostgreSQL Planner Cost Reduction"
                    : "Estimated Cost Reduction (heuristic — no workload DB)"}
                  : {costReduction}%
                </span>
              </div>
            )}

            <div className="flex rounded-lg border border-border bg-secondary/40 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setActiveTab("optimized")}
                className={`px-2.5 py-1 rounded-md transition-colors ${
                  activeTab === "optimized"
                    ? "bg-primary text-primary-foreground font-medium"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Optimized
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("rewritten")}
                className={`px-2.5 py-1 rounded-md transition-colors ${
                  activeTab === "rewritten"
                    ? "bg-primary text-primary-foreground font-medium"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Rewritten
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("formatted")}
                className={`px-2.5 py-1 rounded-md transition-colors ${
                  activeTab === "formatted"
                    ? "bg-primary text-primary-foreground font-medium"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Formatted
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("original")}
                className={`px-2.5 py-1 rounded-md transition-colors ${
                  activeTab === "original"
                    ? "bg-primary text-primary-foreground font-medium"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Original
              </button>
            </div>

            <button
              onClick={copy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
            >
              {copied ? (
                <Check className="size-3.5 text-emerald" />
              ) : (
                <Copy className="size-3.5" />
              )}
              {copied ? "Copied" : "Copy"}
            </button>
            <button
              onClick={download}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
            >
              <Download className="size-3.5" />
              Download
            </button>
          </div>
        }
      />

      <div className="p-4 space-y-4">
        {!isRewritten && activeTab === "optimized" ? (
          <div className="space-y-4">
            <div className="rounded-lg border border-primary/20 bg-primary/5 p-3.5 text-xs text-foreground flex items-center gap-2.5">
              <CheckCircle2 className="size-4 text-primary shrink-0" />
              <span>
                No AST query rewriting was required. The original SQL statement already employs explicit joins and sargable predicates.
              </span>
            </div>
            <CodeBlock code={originalQuery} />
          </div>
        ) : (
          <CodeBlock code={queryToDisplay} />
        )}

        {candidates.length > 1 && activeTab === "optimized" && (
          <div className="rounded-lg border border-border bg-secondary/20 p-3.5 text-xs space-y-2 font-mono">
            <div className="flex items-center justify-between text-muted-foreground font-sans font-medium text-xs">
              <span className="flex items-center gap-1.5">
                <Layers className="size-3.5 text-cyan" />
                Candidate Evaluation Pool ({candidates.length} candidates analyzed)
              </span>
              <span>Winner: {selectedCandidateId || "cand_baseline"}</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2 pt-1">
              {candidates.map((c) => (
                <div
                  key={c.candidate_id}
                  className={`p-2 rounded border text-xs ${
                    c.is_winner
                      ? "border-emerald/40 bg-emerald/10 text-emerald-foreground"
                      : c.validation_status === "REJECTED"
                      ? "border-destructive/30 bg-destructive/5 text-muted-foreground"
                      : "border-border bg-background/50 text-foreground"
                  }`}
                >
                  <div className="flex items-center justify-between font-semibold">
                    <span>{c.rule_id}</span>
                    <span className="text-[10px] uppercase font-bold">
                      {c.is_winner ? "Selected" : c.validation_status}
                    </span>
                  </div>
                  {c.cost_estimate !== undefined && c.cost_estimate !== null && (
                    <div className="text-[11px] text-muted-foreground mt-1">
                      {c.evaluation_mode === "DATABASE_EVIDENCE" ? "Planner cost" : "Est. cost"}
                      : {c.cost_estimate.toLocaleString()} {c.cost_reduction_percent ? `(-${c.cost_reduction_percent}%)` : ""}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-border px-5 py-3 font-mono text-xs text-muted-foreground">
        <div className="flex items-center gap-3">
          <span className={isRewritten ? "text-emerald" : "text-cyan"}>
            Status: {status}
          </span>
          {confidence && (
            <span className="text-purple">Confidence: {confidence}</span>
          )}
        </div>
        <span>UTF-8 · Layered SQL Engine (Format · Rewrite · Optimize)</span>
      </footer>
    </GlassPanel>
  );
}
