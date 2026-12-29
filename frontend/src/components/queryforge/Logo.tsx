interface LogoProps {
  size?: number;
  withWordmark?: boolean;
}

export function Logo({ size = 28, withWordmark = true }: LogoProps) {
  return (
    <span className="flex items-center gap-2.5">
      <svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        aria-hidden
        className="text-primary"
      >
        <rect x="0.75" y="0.75" width="30.5" height="30.5" rx="9" stroke="currentColor" strokeOpacity="0.3" />
        <circle cx="14.5" cy="15.5" r="6.5" stroke="currentColor" strokeWidth="1.6" />
        <path d="M19 20L25 26" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        <path
          d="M7 24.5C10 24.5 12 21 14.5 16.5C17 12 19 8.5 22 8.5"
          stroke="currentColor"
          strokeOpacity="0.45"
          strokeWidth="1.2"
          strokeLinecap="round"
        />
      </svg>
      {withWordmark ? (
        <span className="text-[15px] font-semibold tracking-tight">
          Opti<span className="text-primary">QL</span>
        </span>
      ) : null}
    </span>
  );
}
