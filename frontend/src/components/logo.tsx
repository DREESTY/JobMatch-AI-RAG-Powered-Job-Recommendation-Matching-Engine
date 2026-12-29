import { useId } from "react";

import { cn } from "@/lib/utils";

export function Logo({ className }: { className?: string }) {
  // Unique, because a gradient inside a hidden element does not work for the others.
  const gradient = useId();
  return (
    <span className={cn("inline-flex items-center gap-2.5 text-lg font-extrabold tracking-tight", className)}>
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
        <defs>
          <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#8a6bff" />
            <stop offset="1" stopColor="#5b38d8" />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="9" fill={`url(#${gradient})`} />
        <circle cx="13" cy="16" r="6" fill="none" stroke="#fff" strokeWidth="2.5" />
        <circle cx="19" cy="16" r="6" fill="none" stroke="#fff" strokeWidth="2.5" strokeOpacity=".65" />
      </svg>
      JobMatch AI
    </span>
  );
}
