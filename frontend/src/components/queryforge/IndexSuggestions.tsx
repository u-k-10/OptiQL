import { Check, Copy, KeyRound, TrendingDown, Layers } from "lucide-react";
import { useState } from "react";
import type { IndexRecommendation } from "@/types/api";
import { CodeBlock } from "./CodeBlock";
import { GlassPanel, PanelHeader } from "./GlassPanel";
import { toast } from "sonner";

interface IndexSuggestionsProps {
  indexes?: IndexRecommendation[];
}

export function IndexSuggestions({ indexes = [] }: IndexSuggestionsProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const copy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      toast.success("Index DDL copied to clipboard");
      setTimeout(() => setCopiedId(null), 1600);
    } catch {
      toast.error("Failed to copy index DDL");
      setCopiedId(null);
    }
  };

  return (
    <GlassPanel hover>
      <PanelHeader
        icon={<KeyRound className="size-4" />}
        title="Recommended Indexes"
        description="Database index recommendations generated from query predicates, joins, and schema DDL"
        action={
          <span className="rounded-full border border-border bg-secondary/60 px-2.5 py-1 font-mono text-xs text-muted-foreground">
            {indexes.length} recommendation{indexes.length === 1 ? "" : "s"}
          </span>
        }
      />

      {indexes.length === 0 ? (
        <div className="flex flex-col items-center justify-center p-8 text-center">
          <div className="flex size-12 items-center justify-center rounded-2xl border border-border bg-secondary/50 text-muted-foreground">
            <Layers className="size-6 text-muted-foreground" />
          </div>
          <h4 className="mt-4 text-sm font-medium">No Index Additions Recommended</h4>
          <p className="mt-1 max-w-sm text-xs text-muted-foreground">
            Existing indexes and primary keys cover all query predicates, or no missing indexes were identified for this query.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 p-4 lg:grid-cols-3">
          {indexes.map((idx, i) => (
            <article
              key={`${idx.table}-${i}`}
              className="group flex flex-col rounded-xl border border-border bg-surface-2/40 p-4 transition-colors hover:border-primary/40"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs text-primary font-semibold">
                  {idx.table} ({idx.type})
                </span>
                <span className="inline-flex items-center gap-1 rounded-md bg-emerald/10 px-2 py-0.5 text-[11px] font-medium text-emerald">
                  <TrendingDown className="size-3" />
                  {idx.confidence} confidence
                </span>
              </div>

              <CodeBlock
                code={idx.suggested_index}
                showLineNumbers={false}
                className="mt-3 p-3 text-xs"
              />

              <p className="mt-3 flex-1 text-xs leading-relaxed text-muted-foreground">
                {idx.reason}
              </p>

              {idx.caveats && idx.caveats.length > 0 && (
                <div className="mt-2 text-[11px] text-amber/80 font-mono">
                  Caveats: {idx.caveats.join("; ")}
                </div>
              )}

              <button
                onClick={() => copy(`${idx.table}-${i}`, idx.suggested_index)}
                className="mt-4 inline-flex items-center justify-center gap-2 rounded-lg border border-border px-3 py-2 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
              >
                {copiedId === `${idx.table}-${i}` ? (
                  <Check className="size-3.5 text-emerald" />
                ) : (
                  <Copy className="size-3.5" />
                )}
                {copiedId === `${idx.table}-${i}` ? "Copied DDL" : "Copy DDL"}
              </button>
            </article>
          ))}
        </div>
      )}
    </GlassPanel>
  );
}
