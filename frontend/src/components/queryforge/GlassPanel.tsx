import { cn } from "@/lib/utils";
import type { ReactNode } from "react";

interface PanelProps {
  children: ReactNode;
  className?: string;
  hover?: boolean;
  id?: string;
}

export function GlassPanel({ children, className, hover = false, id }: PanelProps) {
  return (
    <section id={id} className={cn("glass rounded-2xl", hover && "hover-lift", className)}>
      {children}
    </section>
  );
}

interface PanelHeaderProps {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}

export function PanelHeader({ icon, title, description, action, className }: PanelHeaderProps) {
  return (
    <header
      className={cn(
        "flex flex-wrap items-center justify-between gap-4 border-b border-border px-5 py-4",
        className,
      )}
    >
      <div className="flex items-center gap-3">
        {icon ? (
          <span className="flex size-9 items-center justify-center rounded-xl bg-secondary text-primary">
            {icon}
          </span>
        ) : null}
        <div>
          <h3 className="text-sm font-semibold tracking-tight">{title}</h3>
          {description ? (
            <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>
          ) : null}
        </div>
      </div>
      {action}
    </header>
  );
}
