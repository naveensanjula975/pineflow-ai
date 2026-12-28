export const Logo = ({ compact }: { compact?: boolean }) => (
  <span className="inline-flex items-center gap-2.5 font-semibold tracking-tight">
    <svg viewBox="0 0 32 32" className="size-7 shrink-0" aria-hidden>
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <path d="M16 5 9 14h4l-6 8h7v5h4v-5h7l-6-8h4z" className="fill-text" />
    </svg>
    <span className={compact ? "sr-only" : undefined}>PineFlow AI</span>
  </span>
);
