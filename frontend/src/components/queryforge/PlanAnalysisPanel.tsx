import React, { useState } from "react";
import type { BenchmarkResponse, PlanAnalysisResponse, PlanNode, SQLDialect } from "../../types/api";
import { planService } from "../../services/plan";
import { GlassPanel, PanelHeader } from "./GlassPanel";
import {
  GitCompareArrows,
  Play,
  Loader2,
  AlertTriangle,
  ShieldAlert,
  Cpu,
  Database,
  HardDrive,
  Sparkles,
  ChevronRight,
  ChevronDown,
  TrendingDown,
  Gauge,
} from "lucide-react";
import { toast } from "sonner";

interface PlanAnalysisPanelProps {
  planData?: PlanAnalysisResponse | null;
  dialect?: SQLDialect;
  originalQuery?: string;
  optimizedQuery?: string | null;
  onPlanAnalyzed?: (data: PlanAnalysisResponse) => void;
}

function PlanTreeNode({ node, depth = 0 }: { node: PlanNode; depth?: number }) {
  const [expanded, setExpanded] = useState(true);
  const hasChildren = node.children && node.children.length > 0;

  return (
    <div className="text-xs font-mono">
      <div
        onClick={() => hasChildren && setExpanded(!expanded)}
        className={`flex flex-wrap items-center justify-between gap-2 p-2 rounded-lg transition-colors hover:bg-secondary/40 ${
          hasChildren ? "cursor-pointer" : ""
        }`}
        style={{ paddingLeft: `${depth * 1.25 + 0.5}rem` }}
      >
        <div className="flex items-center gap-2">
          {hasChildren ? (
            expanded ? (
              <ChevronDown className="size-3.5 text-muted-foreground" />
            ) : (
              <ChevronRight className="size-3.5 text-muted-foreground" />
            )
          ) : (
            <span className="size-3.5 inline-block" />
          )}
          <span className="font-semibold text-primary">{node.node_type}</span>
          {node.relation_name && (
            <span className="rounded bg-secondary/80 px-1.5 py-0.5 text-muted-foreground">
              on {node.relation_name}
            </span>
          )}
          {node.alias && node.alias !== node.relation_name && (
            <span className="text-muted-foreground">AS {node.alias}</span>
          )}
        </div>

        <div className="flex items-center gap-3 text-muted-foreground">
          <span>cost: {node.startup_cost}..{node.total_cost}</span>
          <span>rows: {node.plan_rows.toLocaleString()}</span>
          {node.actual_time_ms !== null && node.actual_time_ms !== undefined && (
            <span className="text-cyan">{node.actual_time_ms} ms</span>
          )}
          {node.shared_read_blocks !== null && node.shared_read_blocks !== undefined && node.shared_read_blocks > 0 && (
            <span className="text-amber">{node.shared_read_blocks} disk reads</span>
          )}
        </div>
      </div>

      {expanded && hasChildren && (
        <div className="border-l border-border/60 ml-4">
          {node.children.map((child, i) => (
            <PlanTreeNode key={`${child.node_type}-${i}`} node={child} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}

export function PlanAnalysisPanel({
  planData,
  dialect = "postgres",
  originalQuery,
  optimizedQuery,
  onPlanAnalyzed,
}: PlanAnalysisPanelProps) {
  const [inputPlan, setInputPlan] = useState("");
  const [loading, setLoading] = useState(false);
  const [benchmarkLoading, setBenchmarkLoading] = useState(false);
  const [currentPlan, setCurrentPlan] = useState<PlanAnalysisResponse | null>(planData || null);
  const [benchmarkData, setBenchmarkData] = useState<BenchmarkResponse | null>(null);

  const handleAnalyzePlan = async () => {
    if (!inputPlan.trim()) {
      toast.error("Please paste an EXPLAIN plan string or JSON structure.");
      return;
    }

    setLoading(true);
    try {
      let parsedPlan: any = inputPlan.trim();
      try {
        parsedPlan = JSON.parse(inputPlan);
      } catch {
        // text plan format
      }

      const res = await planService.analyzePlan({
        plan: parsedPlan,
        dialect,
      });

      setCurrentPlan(res);
      if (onPlanAnalyzed) onPlanAnalyzed(res);
      toast.success("Execution plan analyzed successfully!");
    } catch (err: any) {
      toast.error(err.message || "Failed to parse execution plan");
    } finally {
      setLoading(false);
    }
  };

  const handleRunBenchmark = async () => {
    if (!originalQuery) {
      toast.error("Please provide an original query in the workspace.");
      return;
    }

    setBenchmarkLoading(true);
    try {
      const res = await planService.compareBenchmark({
        original_query: originalQuery,
        optimized_query: optimizedQuery || null,
        dialect,
        mode: "estimated",
      });
      setBenchmarkData(res);
      toast.success("Plan benchmark comparison completed!");
    } catch (err: any) {
      toast.error(err.message || "Failed to execute benchmark comparison");
    } finally {
      setBenchmarkLoading(false);
    }
  };

  const samplePlan = `[
  {
    "Plan": {
      "Node Type": "Seq Scan",
      "Relation Name": "orders",
      "Startup Cost": 0.00,
      "Total Cost": 1420.50,
      "Plan Rows": 100000,
      "Plan Width": 32,
      "Filter": "(total_amount > 500)"
    }
  }
]`;

  return (
    <GlassPanel hover id="plan-analyzer">
      <PanelHeader
        icon={<GitCompareArrows className="size-4" />}
        title="Execution Plan Diagnostics & Benchmarking"
        description="Ingest PostgreSQL EXPLAIN JSON/text plans or compare original vs optimized cost"
      />

      <div className="p-5 space-y-5">
        {/* Benchmark Execution Card */}
        {originalQuery && (
          <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="text-xs font-semibold text-foreground flex items-center gap-1.5">
                  <Gauge className="size-3.5 text-primary" />
                  PostgreSQL Plan Cost Comparison
                </h4>
                <p className="text-[11px] text-muted-foreground">
                  Estimate and compare execution planner cost between original and optimized SQL.
                </p>
              </div>
              <button
                type="button"
                onClick={handleRunBenchmark}
                disabled={benchmarkLoading}
                className="inline-flex items-center gap-1.5 rounded-lg bg-primary/90 hover:bg-primary px-3 py-1 text-xs font-medium text-primary-foreground transition-all disabled:opacity-60"
              >
                {benchmarkLoading ? <Loader2 className="size-3 animate-spin" /> : <Play className="size-3" />}
                {benchmarkLoading ? "Comparing…" : "Run Benchmark"}
              </button>
            </div>

            {benchmarkData && (
              <div className="space-y-3 border-t border-primary/15 pt-3">
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <div className="rounded-lg border border-border/60 bg-surface-1/60 p-2.5">
                    <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Original Cost</span>
                    <p className="mt-0.5 font-mono text-base font-semibold text-foreground">
                      {benchmarkData.original_metrics.total_cost.toLocaleString()}
                    </p>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-surface-1/60 p-2.5">
                    <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Optimized Cost</span>
                    <p className="mt-0.5 font-mono text-base font-semibold text-emerald">
                      {benchmarkData.optimized_metrics.total_cost.toLocaleString()}
                    </p>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-surface-1/60 p-2.5">
                    <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Est. Improvement</span>
                    <p className="mt-0.5 font-mono text-base font-semibold text-cyan">
                      {benchmarkData.improvement.cost_reduction_percent > 0
                        ? `-${benchmarkData.improvement.cost_reduction_percent}%`
                        : `${benchmarkData.improvement.cost_reduction_percent}%`}
                    </p>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-surface-1/60 p-2.5">
                    <span className="text-[10px] uppercase tracking-wider text-muted-foreground">Scan Shifts</span>
                    <p className="mt-0.5 font-mono text-xs font-semibold text-foreground">
                      Seq: {benchmarkData.original_metrics.seq_scans} → {benchmarkData.optimized_metrics.seq_scans}
                    </p>
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">{benchmarkData.improvement.summary}</p>
              </div>
            )}
          </div>
        )}

        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted-foreground">
              Paste Custom EXPLAIN / EXPLAIN ANALYZE Output
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setInputPlan(samplePlan)}
                className="rounded-lg border border-border px-2.5 py-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
              >
                Load Sample Plan
              </button>
              <button
                type="button"
                onClick={handleAnalyzePlan}
                disabled={loading}
                className="inline-flex items-center gap-2 rounded-lg bg-primary px-3.5 py-1.5 text-xs font-medium text-primary-foreground hover:opacity-90 transition-opacity disabled:opacity-60"
              >
                {loading ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
                {loading ? "Analyzing…" : "Analyze Plan"}
              </button>
            </div>
          </div>

          <textarea
            value={inputPlan}
            onChange={(e) => setInputPlan(e.target.value)}
            placeholder="Paste EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) or raw text plan output here..."
            className="h-28 w-full rounded-xl border border-border bg-secondary/30 p-3 font-mono text-xs outline-none placeholder:text-muted-foreground/60 focus:border-primary transition-colors"
          />
        </div>

        {currentPlan && (
          <div className="space-y-5 border-t border-border pt-5">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-border bg-surface-2/40 p-3">
                <span className="text-[11px] text-muted-foreground">Total Cost</span>
                <p className="mt-1 font-mono text-lg font-semibold text-primary">
                  {currentPlan.total_cost.toLocaleString()}
                </p>
              </div>
              <div className="rounded-xl border border-border bg-surface-2/40 p-3">
                <span className="text-[11px] text-muted-foreground">Planning Time</span>
                <p className="mt-1 font-mono text-lg font-semibold">
                  {currentPlan.planning_time_ms !== null ? `${currentPlan.planning_time_ms} ms` : "N/A"}
                </p>
              </div>
              <div className="rounded-xl border border-border bg-surface-2/40 p-3">
                <span className="text-[11px] text-muted-foreground">Execution Time</span>
                <p className="mt-1 font-mono text-lg font-semibold">
                  {currentPlan.execution_time_ms !== null ? `${currentPlan.execution_time_ms} ms` : "N/A"}
                </p>
              </div>
              <div className="rounded-xl border border-border bg-surface-2/40 p-3">
                <span className="text-[11px] text-muted-foreground">Plan Nodes</span>
                <p className="mt-1 font-mono text-lg font-semibold text-cyan">
                  {currentPlan.node_count}
                </p>
              </div>
            </div>

            {currentPlan.summary && (
              <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 text-xs leading-relaxed text-foreground">
                <div className="flex items-center gap-2 font-semibold text-primary mb-1">
                  <Sparkles className="size-3.5" />
                  Plan Summary
                </div>
                {currentPlan.summary}
              </div>
            )}

            {currentPlan.bottlenecks && currentPlan.bottlenecks.length > 0 && (
              <div className="space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Detected Plan Bottlenecks ({currentPlan.bottlenecks.length})
                </h4>
                <div className="space-y-2">
                  {currentPlan.bottlenecks.map((b, i) => (
                    <div
                      key={i}
                      className="rounded-xl border border-border bg-secondary/30 p-3.5 text-xs space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-foreground">{b.node_type}</span>
                          {b.relation && (
                            <span className="font-mono text-muted-foreground">({b.relation})</span>
                          )}
                        </div>
                        <span className={`px-2 py-0.5 rounded text-[10px] font-medium uppercase ${
                          b.severity.toLowerCase() === "critical"
                            ? "bg-destructive/10 text-destructive"
                            : b.severity.toLowerCase() === "high"
                            ? "bg-amber/10 text-amber"
                            : "bg-cyan/10 text-cyan"
                        }`}>
                          {b.severity}
                        </span>
                      </div>
                      <p className="text-muted-foreground">{b.description}</p>
                      <p className="text-primary/90 font-medium">Fix: {b.recommendation}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {currentPlan.root_node && (
              <div className="space-y-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Plan Node Tree
                </h4>
                <div className="rounded-xl border border-border bg-surface-2/40 p-3 overflow-x-auto">
                  <PlanTreeNode node={currentPlan.root_node} />
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </GlassPanel>
  );
}
