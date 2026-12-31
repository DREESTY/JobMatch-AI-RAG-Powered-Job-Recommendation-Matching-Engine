"use client";

import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";

const PATIENCE_MS = 5_000;

/**
 * A server on free hosting sleeps when nobody uses it. The first request wakes it, already on
 * the landing page, and visitors learn why the first answer takes so long.
 */
export function ServerWakeUp() {
  const { isSuccess } = useQuery({
    queryKey: ["server-awake"],
    queryFn: () => api("/health"),
    staleTime: Infinity,
    retry: 20,
    retryDelay: 5_000,
  });
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), PATIENCE_MS);
    return () => clearTimeout(timer);
  }, []);
  if (isSuccess || !slow) return null;
  return (
    <div role="status" className="fixed inset-x-4 bottom-4 z-50 mx-auto flex max-w-md items-center gap-3 rounded-xl border bg-card p-4 text-sm shadow-lg">
      <Loader2 className="size-5 shrink-0 animate-spin text-primary" aria-hidden />
      <p>The server is waking up. This can take two to three minutes after a quiet period.</p>
    </div>
  );
}
