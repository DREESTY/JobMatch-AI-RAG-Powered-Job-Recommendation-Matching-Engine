"use client";

import { Bar, BarChart as RechartsBarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export interface BarDatum {
  label: string;
  value: number;
  /** Extra line in the tooltip. */
  note?: string;
}

interface Props {
  data: BarDatum[];
  /** What the numbers count, e.g. "jobs". */
  unit: string;
  layout?: "rows" | "columns";
  caption: string;
}

const TICK = { fill: "var(--muted-foreground)", fontSize: 12, fontWeight: 500 };
const INK = "var(--foreground)";

function ChartTooltip({ active, payload, unit }: { active?: boolean; payload?: { payload: BarDatum }[]; unit: string }) {
  const item = active ? payload?.[0]?.payload : undefined;
  if (!item) return null;
  return (
    <div className="rounded-xl border bg-card px-3 py-2 text-[13px] shadow-lift">
      <p className="font-bold">{item.label}</p>
      <p className="tabular-nums">
        {item.value} {unit}
      </p>
      {item.note && <p className="text-muted-foreground">{item.note}</p>}
    </div>
  );
}

/** Single-series bar chart. The same numbers are available to screen readers as a table. */
export function BarChart({ data, unit, layout = "rows", caption }: Props) {
  const rows = layout === "rows";
  const height = rows ? data.length * 34 + 8 : 230;
  return (
    <figure>
      <div aria-hidden style={{ height }}>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 400, height }}>
          <RechartsBarChart data={data} layout={rows ? "vertical" : "horizontal"} accessibilityLayer={false} margin={rows ? { right: 40 } : { top: 22 }}>
            {!rows && <CartesianGrid vertical={false} stroke="var(--border)" />}
            {rows ? (
              <>
                <XAxis type="number" hide domain={[0, "dataMax"]} />
                <YAxis type="category" dataKey="label" width={138} tick={{ ...TICK, fill: INK }} tickLine={false} axisLine={false} interval={0} />
              </>
            ) : (
              <>
                <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: "var(--border)" }} interval={0} />
                <YAxis allowDecimals={false} width={28} tick={TICK} tickLine={false} axisLine={false} />
              </>
            )}
            <Tooltip cursor={{ fill: "var(--muted)" }} content={<ChartTooltip unit={unit} />} isAnimationActive={false} />
            <Bar dataKey="value" fill="var(--primary)" barSize={rows ? 14 : 24} radius={rows ? [0, 4, 4, 0] : [4, 4, 0, 0]} isAnimationActive={false}>
              {rows && <LabelList dataKey="value" position="right" style={{ fill: INK, fontSize: 12, fontWeight: 700 }} />}
            </Bar>
          </RechartsBarChart>
        </ResponsiveContainer>
      </div>
      {/* A table ignores the width of "sr-only" and would widen the page. */}
      <div className="sr-only">
        <table>
          <caption>{caption}</caption>
          <tbody>
            {data.map((item) => (
              <tr key={item.label}>
                <th scope="row">{item.label}</th>
                <td>
                  {item.value} {unit}
                  {item.note && `, ${item.note}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
