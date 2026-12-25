import { matchLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Match score from 0 to 100. The colour only repeats what number and label say. */
export function ScoreRing({ score, size = 60, className }: { score: number; size?: number; className?: string }) {
  const stroke = size >= 100 ? 9 : 5;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const color = score >= 60 ? "var(--primary)" : score >= 45 ? "#8f7bd8" : "#9296b3";
  return (
    <div
      role="img"
      aria-label={`Match score ${Math.round(score)} out of 100, ${matchLabel(score)}`}
      className={cn("relative grid shrink-0 place-items-center", className)}
      style={{ width: size, height: size }}
    >
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--primary-soft)" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${(circumference * Math.min(score, 100)) / 100} ${circumference}`}
        />
      </svg>
      <span className="absolute font-extrabold tabular-nums" style={{ fontSize: size * 0.3 }}>
        {Math.round(score)}
      </span>
    </div>
  );
}
