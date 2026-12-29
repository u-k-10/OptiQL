import { ArrowRight } from "lucide-react";

export const KPI_STATS = [
  { label: "AST Engine", value: "sqlglot Multi-Dialect" },
  { label: "Analysis Speed", value: "< 50ms AST Parser" },
  { label: "Rules Supported", value: "10+ Anti-Patterns" },
  { label: "AI Reasoning", value: "Semantic Invariants" },
];

export function Hero() {
  return (
    <section className="relative overflow-hidden border-b border-border">
      <div className="aurora pointer-events-none absolute inset-0" />
      <div className="grid-lines pointer-events-none absolute inset-0 opacity-50" />

      <div className="relative mx-auto w-full max-w-7xl px-5 pb-24 pt-24 lg:px-8 lg:pb-32 lg:pt-32">
        <div className="max-w-2xl animate-fade-up">
          <span className="font-mono text-xs uppercase tracking-[0.22em] text-primary">
            SQL performance intelligence
          </span>

          <h1 className="mt-6 text-6xl font-semibold tracking-[-0.04em] sm:text-7xl">
            Opti<span className="text-primary">QL</span>
          </h1>

          <p className="mt-5 text-lg font-medium text-foreground/90 sm:text-xl">
            AI-powered SQL Query Analysis &amp; Optimization Platform
          </p>

          <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-muted-foreground">
            Analyze SQL queries, detect performance bottlenecks, receive optimized queries, index
            recommendations, execution plan diagnostics, and AI-generated explanations.
          </p>

          <div className="mt-9 flex flex-wrap items-center gap-5">
            <a
              href="#workspace"
              className="group inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90"
            >
              Analyze a query
              <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
            </a>
            <a
              href="#plan-analyzer"
              className="inline-flex items-center gap-2 text-sm text-muted-foreground underline-offset-4 transition-colors hover:text-foreground hover:underline"
            >
              Execution plan diagnostics
            </a>
          </div>
        </div>

        <dl className="mt-20 flex flex-wrap gap-x-14 gap-y-6 border-t border-border pt-8">
          {KPI_STATS.map((s) => (
            <div key={s.label}>
              <dd className="text-lg font-medium tracking-tight tabular-nums">{s.value}</dd>
              <dt className="mt-1 text-xs text-muted-foreground">{s.label}</dt>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
