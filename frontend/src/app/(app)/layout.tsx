import { type ReactNode, Suspense } from "react";

import { AppShell } from "@/components/app-shell";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <AppShell>
      {/* Pages read their filters from the URL, which needs a boundary for prerendering. */}
      <Suspense>{children}</Suspense>
    </AppShell>
  );
}
