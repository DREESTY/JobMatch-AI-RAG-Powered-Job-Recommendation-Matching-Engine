import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "./logo";

export const PASSWORD_HINT = "At least 8 characters, with letters and digits or symbols.";

/** Frame of all pages around logging in. */
export function AuthLayout({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <aside className="hidden flex-col justify-between bg-navy p-12 text-white [background-image:radial-gradient(40rem_30rem_at_100%_100%,#5b38d8aa,transparent)] lg:flex">
        <Link href="/">
          <Logo />
        </Link>
        <p className="max-w-md text-[34px] leading-tight font-extrabold tracking-tight">Every score comes with its reasons.</p>
        <p className="max-w-sm text-sm leading-relaxed text-white/65">Your resume and imported jobs are visible to you only. You can delete them at any time in your settings.</p>
      </aside>
      <main className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-sm">
          <Link href="/" className="mb-10 inline-block lg:hidden">
            <Logo />
          </Link>
          <h1 className="text-[28px] font-extrabold">{title}</h1>
          {description && <p className="mt-2 text-muted-foreground">{description}</p>}
          {children}
        </div>
      </main>
    </div>
  );
}

export function FormError({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-xl bg-danger-soft px-3.5 py-3 text-sm font-medium text-danger">
      {children}
    </p>
  );
}
