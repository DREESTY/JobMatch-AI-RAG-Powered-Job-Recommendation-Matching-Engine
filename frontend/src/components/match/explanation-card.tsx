import { Info, Lightbulb, Quote, RefreshCw, Sparkles, ThumbsUp, TriangleAlert } from "lucide-react";

import type { Explanation } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardHeader } from "../ui/card";

interface Props {
  explanation: Explanation;
  llmAvailable: boolean;
  busy: boolean;
  onGenerate: (refresh: boolean) => void;
}

export function ExplanationCard({ explanation, llmAvailable, busy, onGenerate }: Props) {
  const byAi = explanation.generated_by === "llm";
  const sections = [
    { title: "Why it fits", icon: ThumbsUp, items: explanation.strengths, empty: "Nothing in your profile clearly supports this match.", tone: "text-success" },
    { title: "Possible concerns", icon: TriangleAlert, items: explanation.concerns, empty: "No gaps found in the stated requirements.", tone: "text-warning" },
    { title: "How to improve", icon: Lightbulb, items: explanation.suggestions, empty: "No suggestions for this job.", tone: "text-primary" },
  ];
  return (
    <Card aria-busy={busy}>
      <CardHeader
        title="Match explanation"
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={byAi ? "primary" : "neutral"}>{byAi ? `AI-generated · ${explanation.model}` : "Rule-based"}</Badge>
            {llmAvailable && (
              <Button variant={byAi ? "ghost" : "default"} size="sm" loading={busy} onClick={() => onGenerate(byAi)}>
                {!busy && (byAi ? <RefreshCw aria-hidden /> : <Sparkles aria-hidden />)}
                {busy ? "Writing…" : byAi ? "Regenerate" : "Explain with AI"}
              </Button>
            )}
          </div>
        }
      />
      {explanation.notice && (
        <p role="status" className="mb-4 flex items-center gap-2 rounded-xl bg-warning-soft px-4 py-3 text-sm font-medium text-warning">
          <Info className="size-4 shrink-0" aria-hidden /> {explanation.notice}
        </p>
      )}
      <p className="max-w-3xl text-[17px] leading-relaxed">{explanation.summary}</p>
      <div className="mt-7 grid gap-x-8 gap-y-7 md:grid-cols-3">
        {sections.map(({ title, icon: Icon, items, empty, tone }) => (
          <section key={title}>
            <h3 className="flex items-center gap-2 text-sm font-bold">
              <Icon className={`size-4 ${tone}`} aria-hidden /> {title}
            </h3>
            {items.length ? (
              <ul className="mt-3 space-y-2.5 text-sm leading-relaxed">
                {items.map((item) => (
                  <li key={item} className="border-l-2 pl-3">
                    {item}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-sm text-muted-foreground">{empty}</p>
            )}
          </section>
        ))}
      </div>
      {byAi && explanation.evidence.length > 0 && (
        <details className="mt-7 border-t pt-4">
          <summary className="text-sm font-bold">Quotes used by the AI, checked against the originals</summary>
          <ul className="mt-3 space-y-2 text-sm">
            {explanation.evidence.map((item) => (
              <li key={item.source + item.quote} className="flex gap-2">
                <Quote className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden />
                <span>
                  {item.quote} <span className="text-muted-foreground">({item.source === "resume" ? "your resume" : "job description"})</span>
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}
