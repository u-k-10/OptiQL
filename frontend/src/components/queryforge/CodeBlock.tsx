import { cn } from "@/lib/utils";

interface CodeBlockProps {
  code: string;
  className?: string;
  showLineNumbers?: boolean;
}

const KEYWORDS =
  /\b(SELECT|FROM|WHERE|INNER|LEFT|RIGHT|OUTER|JOIN|ON|AND|OR|ORDER BY|GROUP BY|LIMIT|AS|CREATE|INDEX|INCLUDE|DESC|ASC|ANY|ARRAY|IN|NOT|NULL|YEAR|COUNT|SUM)\b/gi;

function highlight(line: string) {
  const parts: Array<{ text: string; kind: "kw" | "str" | "num" | "plain" }> = [];
  const tokenizer = /('[^']*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_]+(?: BY)?)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenizer.exec(line))) {
    if (match.index > last) parts.push({ text: line.slice(last, match.index), kind: "plain" });
    const [raw, str, num] = match;
    if (str) parts.push({ text: raw, kind: "str" });
    else if (num) parts.push({ text: raw, kind: "num" });
    else {
      KEYWORDS.lastIndex = 0;
      parts.push({ text: raw, kind: KEYWORDS.test(raw) ? "kw" : "plain" });
    }
    last = match.index + raw.length;
  }
  if (last < line.length) parts.push({ text: line.slice(last), kind: "plain" });
  return parts;
}

const kindClass: Record<string, string> = {
  kw: "text-primary font-medium",
  str: "text-emerald",
  num: "text-amber",
  plain: "text-foreground/85",
};

export function CodeBlock({ code, className, showLineNumbers = true }: CodeBlockProps) {
  const lines = code.split("\n");
  return (
    <div className={cn("overflow-x-auto rounded-xl bg-background/60 p-4", className)}>
      <pre className="font-mono text-[13px] leading-relaxed">
        <code>
          {lines.map((line, i) => (
            <div key={i} className="flex gap-4 whitespace-pre">
              {showLineNumbers ? (
                <span className="w-6 shrink-0 select-none text-right text-muted-foreground/50">
                  {i + 1}
                </span>
              ) : null}
              <span>
                {highlight(line).map((part, j) => (
                  <span key={j} className={kindClass[part.kind]}>
                    {part.text}
                  </span>
                ))}
              </span>
            </div>
          ))}
        </code>
      </pre>
    </div>
  );
}
