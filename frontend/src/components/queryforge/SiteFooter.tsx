import { Logo } from "./Logo";

const links = ["Dashboard", "History", "Documentation", "Settings"];

export function SiteFooter() {
  return (
    <footer className="border-t border-border">
      <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center justify-between gap-6 px-5 py-10 lg:px-8">
        <div>
          <Logo />
          <p className="mt-3 text-sm text-muted-foreground">Built for developers.</p>
        </div>

        <nav className="flex flex-wrap items-center gap-6">
          {links.map((l) => (
            <a
              key={l}
              href="#workspace"
              className="text-sm text-muted-foreground transition-colors hover:text-foreground"
            >
              {l}
            </a>
          ))}
        </nav>
      </div>
      <div className="border-t border-border">
        <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-4 text-xs text-muted-foreground lg:px-8">
          <span>© {new Date().getFullYear()} OptiQL</span>
          <span className="font-mono">analyzer v2.4 · mock dataset</span>
        </div>
      </div>
    </footer>
  );
}
