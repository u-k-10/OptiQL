import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { CheckCircle2, Loader2, AlertCircle, Sparkles } from "lucide-react";
import { TopNav } from "@/components/queryforge/TopNav";
import { Hero } from "@/components/queryforge/Hero";
import { Workspace, SAMPLE_SQL, SAMPLE_SCHEMA } from "@/components/queryforge/Workspace";
import { PerformanceScoreCard } from "@/components/queryforge/PerformanceScoreCard";
import { IssuesPanel } from "@/components/queryforge/IssuesPanel";
import { OptimizedQueryPanel } from "@/components/queryforge/OptimizedQueryPanel";
import { OptimizationsList } from "@/components/queryforge/OptimizationsList";
import { IndexSuggestions } from "@/components/queryforge/IndexSuggestions";
import { AiExplanation } from "@/components/queryforge/AiExplanation";
import { PlanAnalysisPanel } from "@/components/queryforge/PlanAnalysisPanel";
import { SiteFooter } from "@/components/queryforge/SiteFooter";
import { AuthModal } from "@/components/queryforge/AuthModal";
import { HistoryDrawer } from "@/components/queryforge/HistoryDrawer";
import { optimizeService } from "@/services/optimize";
import type { HistoryDetailResponse, OptimizeResponse, SQLDialect } from "@/types/api";
import { toast } from "sonner";

const title = "OptiQL — AI-powered SQL Query Analysis & Optimization";
const description =
  "Analyze SQL queries, detect bottlenecks, get optimized queries, index recommendations, execution plan diffs, and AI explanations.";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title },
      { name: "description", content: description },
      { property: "og:title", content: title },
      { property: "og:description", content: description },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Index,
});

function Index() {
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<OptimizeResponse | null>(null);
  const [queryText, setQueryText] = useState(SAMPLE_SQL);
  const [schemaText, setSchemaText] = useState(SAMPLE_SCHEMA);
  const [dialect, setDialect] = useState<SQLDialect>("postgres");
  const [usedAi, setUsedAi] = useState(true);

  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);

  const runAnalysis = async (payload: {
    query: string;
    dialect: SQLDialect;
    schema: string | null;
    options: {
      analyze_indexes: boolean;
      use_ai: boolean;
    };
  }) => {
    if (!payload.query.trim()) {
      toast.error("Please enter a SQL query to optimize.");
      return;
    }

    setAnalyzing(true);
    setQueryText(payload.query);
    setSchemaText(payload.schema || "");
    setDialect(payload.dialect);
    setUsedAi(payload.options.use_ai);

    try {
      const response = await optimizeService.optimizeQuery(payload);
      setAnalysisResult(response);
      toast.success("Query analysis and optimization complete!");
      document.getElementById("results")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err: any) {
      toast.error(err.message || "Query optimization failed");
    } finally {
      setAnalyzing(false);
    }
  };  const handleSelectHistory = (detail: HistoryDetailResponse) => {
    setQueryText(detail.query_text);
    setSchemaText(detail.schema_text || "");
    setDialect((detail.dialect as SQLDialect) || "postgres");

    // Convert history detail to OptimizeResponse format for rendering
    const mockFromHistory: OptimizeResponse = {
      status: detail.status,
      message: "Loaded from history record.",
      original_query: detail.query_text,
      dialect: (detail.dialect as SQLDialect) || "postgres",
      optimized_query: detail.optimized_text ?? null,
      analysis: detail.analysis ?? null,
      optimizations: detail.optimizations,
      index_recommendations: detail.index_recommendations,
      execution_plan: detail.plan_analysis ?? null,
      ai_explanation: detail.ai_explanation ?? null,
      warnings: [],
      confidence: detail.confidence ?? null,
    };

    setAnalysisResult(mockFromHistory);
    document.getElementById("results")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <div className="min-h-screen bg-background">
      <TopNav
        onOpenHistory={() => setHistoryOpen(true)}
        onOpenAuth={() => setAuthModalOpen(true)}
      />

      <main>
        <Hero />
        <Workspace
          onAnalyze={runAnalysis}
          analyzing={analyzing}
          initialQuery={queryText}
          initialSchema={schemaText}
          initialDialect={dialect}
        />

        <section id="results" className="mx-auto w-full max-w-7xl px-5 pb-20 lg:px-8">
          <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                Optimization results
              </h2>
              <p className="mt-2 text-sm text-muted-foreground">
                {analysisResult
                  ? `Deterministic and AI optimization report for ${analysisResult.dialect.toUpperCase()}.`
                  : "Submit a query above to generate a full AST diagnostics and index optimization report."}
              </p>
            </div>
            <span className="inline-flex items-center gap-2 rounded-lg border border-border bg-secondary/50 px-3 py-1.5 text-xs text-muted-foreground">
              {analyzing ? (
                <Loader2 className="size-3.5 animate-spin text-primary" />
              ) : analysisResult ? (
                <CheckCircle2 className="size-3.5 text-emerald" />
              ) : (
                <Sparkles className="size-3.5 text-primary" />
              )}
              {analyzing
                ? "Running AST analysis…"
                : analysisResult
                ? `Status: ${analysisResult.status}`
                : "Awaiting query submission"}
            </span>
          </div>

          {analysisResult ? (
            <div className="space-y-6">
              <div className="grid gap-6 lg:grid-cols-[minmax(300px,1fr)_1.7fr]">
                <PerformanceScoreCard
                  score={analysisResult.analysis?.score ?? null}
                  issues={analysisResult.analysis?.issues ?? []}
                />
                <IssuesPanel issues={analysisResult.analysis?.issues ?? []} />
              </div>

              <OptimizedQueryPanel
                originalQuery={analysisResult.original_query}
                formattedQuery={analysisResult.formatted_sql ?? null}
                rewrittenQuery={analysisResult.rewritten_sql ?? null}
                optimizedQuery={analysisResult.optimized_query ?? null}
                status={analysisResult.status}
                confidence={analysisResult.confidence ?? null}
                planComparison={analysisResult.plan_comparison ?? null}
                candidates={analysisResult.candidates ?? []}
                selectedCandidateId={analysisResult.selected_candidate_id ?? null}
              />

              <OptimizationsList optimizations={analysisResult.optimizations} />

              <IndexSuggestions indexes={analysisResult.index_recommendations} />

              <AiExplanation
                explanation={analysisResult.ai_explanation ?? null}
                warnings={analysisResult.warnings}
                confidence={analysisResult.confidence ?? null}
                useAi={usedAi}
              />

              <PlanAnalysisPanel
                dialect={dialect}
                originalQuery={analysisResult.original_query}
                optimizedQuery={analysisResult.optimized_query ?? null}
              />
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-border bg-secondary/20 p-12 text-center">
              <div className="flex size-12 items-center justify-center rounded-2xl border border-border bg-secondary/50 mx-auto text-muted-foreground">
                <Sparkles className="size-6 text-primary" />
              </div>
              <h3 className="mt-4 text-base font-semibold">Ready to Optimize</h3>
              <p className="mt-1 max-w-md mx-auto text-xs text-muted-foreground">
                Click <strong>Optimize Query</strong> in the workspace above to trigger static AST parsing, anti-pattern detection, safe rewrites, index recommendations, and AI semantic reasoning.
              </p>
            </div>
          )}
        </section>
      </main>

      <SiteFooter />

      <AuthModal open={authModalOpen} onOpenChange={setAuthModalOpen} />
      <HistoryDrawer
        open={historyOpen}
        onOpenChange={setHistoryOpen}
        onSelectHistory={handleSelectHistory}
        onOpenAuth={() => setAuthModalOpen(true)}
      />
    </div>
  );
}
