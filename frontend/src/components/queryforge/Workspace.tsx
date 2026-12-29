import { useState, useEffect } from "react";
import { Eraser, FileCode2, Loader2, Play, Terminal, Database as DbIcon, Sparkles, Layers, Sliders } from "lucide-react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { SQLDialect } from "@/types/api";
import { GlassPanel } from "./GlassPanel";

export const SAMPLE_SQL = `SELECT u.id, u.name, o.id AS order_id, o.total_amount
FROM users u, orders o
WHERE u.id = o.user_id
  AND LOWER(u.email) = 'test@example.com'
  AND o.created_at >= '2026-01-01'
ORDER BY o.created_at DESC;`;

export const SAMPLE_SCHEMA = `CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    total_amount NUMERIC(10, 2) NOT NULL,
    status VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);`;

interface WorkspaceProps {
  onAnalyze: (payload: {
    query: string;
    dialect: SQLDialect;
    schema: string | null;
    options: {
      analyze_indexes: boolean;
      use_ai: boolean;
    };
  }) => void;
  analyzing: boolean;
  initialQuery?: string;
  initialSchema?: string;
  initialDialect?: SQLDialect;
}

export function Workspace({
  onAnalyze,
  analyzing,
  initialQuery,
  initialSchema,
  initialDialect = "postgres",
}: WorkspaceProps) {
  const [dialect, setDialect] = useState<SQLDialect>(initialDialect);
  const [sql, setSql] = useState(initialQuery ?? SAMPLE_SQL);
  const [schema, setSchema] = useState(initialSchema ?? SAMPLE_SCHEMA);
  const [showSchema, setShowSchema] = useState(false);
  const [analyzeIndexes, setAnalyzeIndexes] = useState(true);
  const [useAi, setUseAi] = useState(true);

  useEffect(() => {
    if (initialQuery !== undefined) setSql(initialQuery);
  }, [initialQuery]);

  useEffect(() => {
    if (initialSchema !== undefined) setSchema(initialSchema);
  }, [initialSchema]);

  useEffect(() => {
    if (initialDialect !== undefined) setDialect(initialDialect);
  }, [initialDialect]);

  const lineCount = Math.max(sql.split("\n").length, 12);
  const schemaLineCount = Math.max(schema.split("\n").length, 6);

  const handleRun = () => {
    onAnalyze({
      query: sql,
      dialect,
      schema: schema.trim() ? schema : null,
      options: {
        analyze_indexes: analyzeIndexes,
        use_ai: useAi,
      },
    });
  };

  return (
    <section id="workspace" className="mx-auto w-full max-w-7xl px-5 py-16 lg:px-8 lg:py-20">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Query workspace</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Pick your SQL dialect, provide optional schema DDL, and run deterministic + AI optimizations.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-2 rounded-lg border border-border bg-secondary/50 px-3 py-1.5 font-mono text-xs text-muted-foreground">
            <Terminal className="size-3.5 text-cyan" />
            {dialect.toUpperCase()} · Live AST Engine
          </span>
        </div>
      </div>

      <GlassPanel className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Dialect
              </span>
              <Select value={dialect} onValueChange={(v) => setDialect(v as SQLDialect)}>
                <SelectTrigger className="h-9 w-40 rounded-lg border-border bg-secondary/60 text-sm">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="postgres">PostgreSQL</SelectItem>
                  <SelectItem value="mysql">MySQL</SelectItem>
                  <SelectItem value="sqlite">SQLite</SelectItem>
                  <SelectItem value="snowflake">Snowflake</SelectItem>
                  <SelectItem value="bigquery">BigQuery</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <button
              type="button"
              onClick={() => setShowSchema(!showSchema)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                showSchema
                  ? "border-primary/50 bg-primary/10 text-primary"
                  : "border-border bg-secondary/40 text-muted-foreground hover:text-foreground"
              }`}
            >
              <Layers className="size-3.5" />
              {showSchema ? "Hide Schema DDL" : "Attach Schema DDL"}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer select-none">
              <input
                type="checkbox"
                checked={analyzeIndexes}
                onChange={(e) => setAnalyzeIndexes(e.target.checked)}
                className="rounded border-border accent-primary size-3.5"
              />
              Analyze Indexes
            </label>

            <label className="flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer select-none">
              <input
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
                className="rounded border-border accent-primary size-3.5"
              />
              <Sparkles className="size-3 text-purple" />
              Use AI
            </label>

            <div className="h-4 w-px bg-border hidden sm:block" />

            <button
              onClick={() => {
                setSql(SAMPLE_SQL);
                setSchema(SAMPLE_SCHEMA);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-xs text-muted-foreground transition-colors hover:border-cyan/50 hover:text-foreground"
            >
              <FileCode2 className="size-3.5" />
              Load Sample
            </button>

            <button
              onClick={() => {
                setSql("");
                setSchema("");
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-xs text-muted-foreground transition-colors hover:border-destructive/50 hover:text-foreground"
            >
              <Eraser className="size-3.5" />
              Clear
            </button>

            <button
              onClick={handleRun}
              disabled={analyzing || !sql.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-all hover:shadow-[var(--shadow-glow)] disabled:opacity-50"
            >
              {analyzing ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Play className="size-4" />
              )}
              {analyzing ? "Optimizing…" : "Optimize Query"}
            </button>
          </div>
        </div>

        {showSchema && (
          <div className="border-b border-border bg-secondary/10">
            <div className="flex items-center justify-between border-b border-border/60 px-4 py-2 text-xs font-medium text-muted-foreground">
              <span className="flex items-center gap-1.5">
                <DbIcon className="size-3.5 text-cyan" />
                DDL Schema Definition (CREATE TABLE / CREATE INDEX)
              </span>
              <span className="font-mono text-[11px]">{schema.trim() ? `${schema.split("\n").length} lines` : "no schema attached"}</span>
            </div>
            <div className="relative flex">
              <div
                aria-hidden
                className="select-none border-r border-border bg-background/40 px-3 py-3 font-mono text-[12px] leading-relaxed text-muted-foreground/40"
              >
                {Array.from({ length: schemaLineCount }, (_, i) => (
                  <div key={i}>{i + 1}</div>
                ))}
              </div>
              <textarea
                value={schema}
                onChange={(e) => setSchema(e.target.value)}
                spellCheck={false}
                placeholder="CREATE TABLE users (id SERIAL PRIMARY KEY, ...);"
                className="min-h-[140px] w-full resize-y bg-transparent px-4 py-3 font-mono text-[12px] leading-relaxed outline-none placeholder:text-muted-foreground/60"
              />
            </div>
          </div>
        )}

        <div className="relative flex">
          <div
            aria-hidden
            className="select-none border-r border-border bg-background/40 px-3 py-4 font-mono text-[13px] leading-relaxed text-muted-foreground/40"
          >
            {Array.from({ length: lineCount }, (_, i) => (
              <div key={i}>{i + 1}</div>
            ))}
          </div>
          <textarea
            value={sql}
            onChange={(e) => setSql(e.target.value)}
            spellCheck={false}
            placeholder="Paste your SQL statement here (e.g. SELECT * FROM users u, orders o WHERE ...)"
            className="min-h-[280px] w-full resize-y bg-transparent px-4 py-4 font-mono text-[13px] leading-relaxed outline-none placeholder:text-muted-foreground/60"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5 font-mono text-xs text-muted-foreground">
          <span>{sql.trim() ? `${sql.trim().split(/\s+/).length} tokens` : "empty buffer"}</span>
          <span>UTF-8 · {dialect} · Deterministic AST + Semantic Validator</span>
        </div>
      </GlassPanel>
    </section>
  );
}
