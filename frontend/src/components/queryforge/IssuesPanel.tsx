import { AlertTriangle, Info, ShieldAlert, TriangleAlert, CheckCircle2 } from "lucide-react";
import type { DetectedIssue, IssueSeverity } from "@/types/api";
import { GlassPanel, PanelHeader } from "./GlassPanel";

const defaultMeta = {
  label: "Info",
  icon: Info,
  text: "text-cyan",
  ring: "ring-cyan/30",
  bg: "bg-cyan/10",
};

const severityMeta: Record<
  IssueSeverity,
  { label: string; icon: typeof AlertTriangle; text: string; ring: string; bg: string }
> = {
  critical: {
    label: "Critical",
    icon: ShieldAlert,
    text: "text-destructive",
    ring: "ring-destructive/30",
    bg: "bg-destructive/10",
  },
  high: {
    label: "High",
    icon: ShieldAlert,
    text: "text-destructive",
    ring: "ring-destructive/30",
    bg: "bg-destructive/10",
  },
  medium: {
    label: "Medium",
    icon: TriangleAlert,
    text: "text-amber",
    ring: "ring-amber/30",
    bg: "bg-amber/10",
  },
  low: {
    label: "Low",
    icon: Info,
    text: "text-cyan",
    ring: "ring-cyan/30",
    bg: "bg-cyan/10",
  },
  info: defaultMeta,
};

interface IssuesPanelProps {
  issues?: DetectedIssue[];
}

export function IssuesPanel({ issues = [] }: IssuesPanelProps) {
  const criticalCount = issues.filter(
    (i) => i.severity === "critical" || i.severity === "high"
  ).length;
  const warningCount = issues.filter(
    (i) => i.severity === "medium"
  ).length;
  const infoCount = issues.filter(
    (i) => i.severity === "low" || i.severity === "info"
  ).length;

  return (
    <GlassPanel hover className="flex flex-col">
      <PanelHeader
        icon={<AlertTriangle className="size-4" />}
        title="Detected Anti-Patterns & Bottlenecks"
        description={`${issues.length} diagnostic finding${issues.length === 1 ? "" : "s"} identified`}
        action={
          <span className="rounded-full border border-border bg-secondary/60 px-2.5 py-1 font-mono text-xs text-muted-foreground">
            {criticalCount} critical · {warningCount} warning · {infoCount} info
          </span>
        }
      />

      {issues.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
          <div className="flex size-12 items-center justify-center rounded-2xl border border-emerald/30 bg-emerald/10 text-emerald">
            <CheckCircle2 className="size-6" />
          </div>
          <h4 className="mt-4 text-sm font-medium">Zero Anti-Patterns Detected</h4>
          <p className="mt-1 max-w-sm text-xs text-muted-foreground">
            This query follows optimal SQL practices with explicit joins, clean projection, and sargable predicates.
          </p>
        </div>
      ) : (
        <ul className="divide-y divide-border">
          {issues.map((issue, idx) => {
            const meta = severityMeta[issue.severity] ?? defaultMeta;
            const Icon = meta.icon;

            return (
              <li
                key={`${issue.type}-${idx}`}
                className="group flex gap-4 px-5 py-4 transition-colors hover:bg-secondary/40"
              >
                <span
                  className={`mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl ring-1 ${meta.bg} ${meta.ring} ${meta.text}`}
                >
                  <Icon className="size-4" />
                </span>
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h4 className="text-sm font-medium">{issue.message}</h4>
                    <span
                      className={`text-[10px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded ${meta.bg} ${meta.text}`}
                    >
                      {issue.severity}
                    </span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {issue.type}
                    </span>
                    {issue.location && (
                      <span className="font-mono text-[11px] text-muted-foreground/60">
                        ({issue.location})
                      </span>
                    )}
                  </div>

                  <p className="text-xs leading-relaxed text-muted-foreground">
                    {issue.explanation}
                  </p>

                  <div className="flex items-start gap-1.5 rounded-md bg-secondary/60 p-2 text-xs text-foreground/90">
                    <span className="font-medium text-primary">Recommendation:</span>
                    <span>{issue.recommendation}</span>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </GlassPanel>
  );
}
