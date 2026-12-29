import { useEffect, useState } from "react";
import { Gauge, ShieldCheck, AlertCircle } from "lucide-react";
import type { DetectedIssue } from "@/types/api";
import { GlassPanel, PanelHeader } from "./GlassPanel";

const SIZE = 200;
const STROKE = 14;
const R = (SIZE - STROKE) / 2;
const C = 2 * Math.PI * R;

interface PerformanceScoreCardProps {
  score?: number | null;
  issues?: DetectedIssue[];
}

export function PerformanceScoreCard({ score = 100, issues = [] }: PerformanceScoreCardProps) {
  const [progress, setProgress] = useState(0);

  // Compute calculated score if not provided directly
  const calculatedScore = score ?? Math.max(
    10,
    100 -
      issues.reduce((acc, issue) => {
        if (issue.severity === "critical") return acc + 25;
        if (issue.severity === "high") return acc + 15;
        if (issue.severity === "medium") return acc + 10;
        if (issue.severity === "low") return acc + 5;
        return acc + 2;
      }, 0)
  );

  useEffect(() => {
    const id = requestAnimationFrame(() => setProgress(calculatedScore));
    return () => cancelAnimationFrame(id);
  }, [calculatedScore]);

  // Compute category scores
  const hasIndexIssue = issues.some((i) => i.type.includes("INDEX") || i.type.includes("SCAN"));
  const hasJoinIssue = issues.some((i) => i.type.includes("JOIN") || i.type.includes("CARTESIAN"));
  const hasPredicateIssue = issues.some((i) => i.type.includes("LIKE") || i.type.includes("FUNCTION") || i.type.includes("WHERE"));
  const hasProjectionIssue = issues.some((i) => i.type.includes("STAR") || i.type.includes("PROJECT"));

  const breakdown = [
    {
      label: "Index coverage",
      value: hasIndexIssue ? 55 : 95,
      token: "primary",
    },
    {
      label: "Join efficiency",
      value: hasJoinIssue ? 48 : 92,
      token: "purple",
    },
    {
      label: "Predicate sargability",
      value: hasPredicateIssue ? 52 : 90,
      token: "cyan",
    },
    {
      label: "Projection cost",
      value: hasProjectionIssue ? 60 : 96,
      token: "emerald",
    },
  ];

  const getTier = () => {
    if (calculatedScore >= 90) {
      return {
        label: "Optimal · Query meets production performance standards",
        color: "text-emerald border-emerald/30 bg-emerald/10",
      };
    }
    if (calculatedScore >= 75) {
      return {
        label: "Good · Minor optimization opportunities available",
        color: "text-cyan border-cyan/30 bg-cyan/10",
      };
    }
    if (calculatedScore >= 50) {
      return {
        label: `Notice · ${issues.length} performance issue${issues.length === 1 ? "" : "s"} identified`,
        color: "text-amber border-amber/30 bg-amber/10",
      };
    }
    return {
      label: `Critical · ${issues.length} anti-patterns impacting database latency`,
      color: "text-destructive border-destructive/30 bg-destructive/10",
    };
  };

  const tier = getTier();

  return (
    <GlassPanel hover className="flex flex-col">
      <PanelHeader
        icon={<Gauge className="size-4" />}
        title="Query Health Score"
        description="AST-derived performance & anti-pattern assessment"
      />
      <div className="flex flex-1 flex-col items-center gap-6 px-5 py-7">
        <div className="relative">
          <svg width={SIZE} height={SIZE} className="-rotate-90">
            <defs>
              <linearGradient id="qf-score" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="var(--color-primary)" />
                <stop offset="60%" stopColor="var(--color-purple)" />
                <stop offset="100%" stopColor="var(--color-cyan)" />
              </linearGradient>
            </defs>
            <circle
              cx={SIZE / 2}
              cy={SIZE / 2}
              r={R}
              fill="none"
              stroke="var(--color-secondary)"
              strokeWidth={STROKE}
            />
            <circle
              cx={SIZE / 2}
              cy={SIZE / 2}
              r={R}
              fill="none"
              stroke="url(#qf-score)"
              strokeWidth={STROKE}
              strokeLinecap="round"
              strokeDasharray={C}
              strokeDashoffset={C - (C * progress) / 100}
              style={{ transition: "stroke-dashoffset 1.4s cubic-bezier(0.16,1,0.3,1)" }}
            />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-5xl font-semibold tracking-tight tabular-nums">
              {calculatedScore}
            </span>
            <span className="text-xs text-muted-foreground">out of 100</span>
          </div>
        </div>

        <span className={`rounded-full border px-3 py-1 text-xs font-medium text-center ${tier.color}`}>
          {tier.label}
        </span>

        <div className="w-full space-y-3.5">
          {breakdown.map((b) => (
            <div key={b.label}>
              <div className="flex items-center justify-between text-xs">
                <span className="text-muted-foreground">{b.label}</span>
                <span className="font-mono tabular-nums">{b.value}%</span>
              </div>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-secondary">
                <div
                  className="h-full rounded-full transition-[width] duration-1000 ease-out"
                  style={{
                    width: `${b.value}%`,
                    background: `var(--color-${b.token})`,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </GlassPanel>
  );
}
