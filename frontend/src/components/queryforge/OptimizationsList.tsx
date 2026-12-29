import React from "react";
import type { OptimizationItem } from "../../types/api";
import { GlassPanel, PanelHeader } from "./GlassPanel";
import { Zap, ShieldCheck, CheckCircle2, ArrowRight } from "lucide-react";
import { CodeBlock } from "./CodeBlock";

interface OptimizationsListProps {
  optimizations: OptimizationItem[];
}

export function OptimizationsList({ optimizations }: OptimizationsListProps) {
  if (!optimizations || optimizations.length === 0) {
    return null;
  }

  return (
    <GlassPanel hover>
      <PanelHeader
        icon={<Zap className="size-4" />}
        title="Applied Optimizations"
        description={`${optimizations.length} rule-based transformations applied`}
        action={
          <span className="rounded-full border border-emerald/30 bg-emerald/10 px-2.5 py-1 text-xs font-medium text-emerald flex items-center gap-1.5">
            <ShieldCheck className="size-3.5" />
            Verified Semantics
          </span>
        }
      />

      <div className="divide-y divide-border">
        {optimizations.map((item, idx) => (
          <div key={`${item.rule_id}-${idx}`} className="p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="flex size-6 items-center justify-center rounded-full bg-primary/10 text-primary">
                  <CheckCircle2 className="size-3.5" />
                </span>
                <h4 className="text-sm font-medium">{item.description}</h4>
              </div>
              <div className="flex items-center gap-2 font-mono text-[11px]">
                <span className="rounded bg-secondary/80 px-2 py-0.5 text-muted-foreground">
                  {item.rule_id}
                </span>
                <span className="rounded bg-emerald/10 px-2 py-0.5 text-emerald font-medium">
                  {item.safety}
                </span>
                <span className="rounded bg-secondary/80 px-2 py-0.5 text-cyan">
                  {item.confidence} confidence
                </span>
              </div>
            </div>

            <p className="text-xs leading-relaxed text-muted-foreground">
              {item.reason}
            </p>

            {item.original_fragment && item.optimized_fragment && (
              <div className="grid gap-3 pt-1 sm:grid-cols-2">
                <div className="space-y-1">
                  <span className="font-mono text-[11px] text-muted-foreground">Before</span>
                  <CodeBlock code={item.original_fragment} showLineNumbers={false} className="text-xs p-2.5" />
                </div>
                <div className="space-y-1">
                  <span className="font-mono text-[11px] text-emerald">After (Rewritten)</span>
                  <CodeBlock code={item.optimized_fragment} showLineNumbers={false} className="text-xs p-2.5 border-emerald/30" />
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </GlassPanel>
  );
}
