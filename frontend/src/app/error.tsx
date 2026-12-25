"use client";

import { ErrorState } from "@/components/states";

export default function ErrorPage({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-20">
      <ErrorState error={error} onRetry={reset} />
    </main>
  );
}
