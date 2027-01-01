"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Database, FileUser, LayoutDashboard, LogOut, Menu, Search, Settings, Sparkles, TrendingUp, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { toast } from "sonner";

import { api, errorMessage } from "@/lib/api";
import { useMe, useSignInOptions } from "@/lib/queries";
import type { MessageResponse } from "@/lib/types";
import { useScrollArea } from "@/lib/use-scroll-area";
import { cn } from "@/lib/utils";

import { Logo } from "./logo";
import { ErrorState, Skeleton } from "./states";
import { Button } from "./ui/button";

const LINKS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/recommendations", label: "Recommended", icon: Sparkles },
  { href: "/jobs", label: "Find jobs", icon: Search },
  { href: "/skill-gaps", label: "Skill gaps", icon: TrendingUp },
  { href: "/profile", label: "Resume & profile", icon: FileUser },
  { href: "/settings", label: "Settings", icon: Settings },
];
const ADMIN_LINK = { href: "/sources", label: "Job sources", icon: Database };

/** Listings can be read without an account. Some job boards make that a condition. */
const isPublic = (pathname: string) => /^\/jobs(\/\d+)?$/.test(pathname);

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useMe();
  // Remembers where the menu was opened, so that navigating closes it.
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const menuOpen = menuPath === pathname;
  const signedOut = me.data === null;
  const { ref: content, onScroll } = useScrollArea<HTMLElement>();

  const guest = signedOut && isPublic(pathname);
  const links = guest ? LINKS.filter((link) => link.href === "/jobs") : me.data?.is_admin ? [...LINKS, ADMIN_LINK] : LINKS;

  useEffect(() => {
    if (signedOut && !guest) router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
  }, [signedOut, guest, router]);

  async function logOut() {
    try {
      await api("/auth/logout", { method: "POST" });
      // A full page load drops all cached data of this user.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  if (me.isError) {
    return (
      <main className="mx-auto max-w-xl px-4 py-20">
        <ErrorState error={me.error} onRetry={() => queryClient.invalidateQueries({ queryKey: ["me"] })} />
      </main>
    );
  }

  return (
    // The document itself never scrolls here: the navigation stays, and only <main> moves.
    <div className="flex h-dvh flex-col overflow-hidden lg:flex-row print:block print:h-auto print:overflow-visible">
      <a href="#content" className="sr-only z-50 rounded-lg bg-white px-4 py-2 font-semibold focus:not-sr-only focus:fixed focus:top-3 focus:left-3">
        Skip to content
      </a>
      <div className="z-30 max-h-full shrink-0 bg-navy text-white lg:w-64 print:hidden">
        <div className="flex h-full max-h-dvh flex-col [background-image:radial-gradient(22rem_18rem_at_0%_100%,#5b38d866,transparent)]">
          <div className="flex items-center justify-between px-4 py-3 lg:px-6 lg:py-6">
            <Link href={guest ? "/" : "/dashboard"}>
              <Logo />
            </Link>
            <button
              type="button"
              className="grid size-10 place-items-center rounded-xl hover:bg-white/10 lg:hidden"
              aria-expanded={menuOpen}
              aria-controls="navigation"
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              onClick={() => setMenuPath(menuOpen ? null : pathname)}
            >
              {menuOpen ? <X className="size-5" /> : <Menu className="size-5" />}
            </button>
          </div>
          <div id="navigation" className={cn("min-h-0 flex-1 flex-col overflow-y-auto px-3 pb-4 lg:flex", menuOpen ? "flex" : "hidden")}>
            <nav aria-label="Main" className="space-y-1">
              {links.map(({ href, label, icon: Icon }) => {
                const active = pathname === href || pathname.startsWith(`${href}/`);
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition-colors",
                      active ? "bg-white/14 text-white" : "text-white/65 hover:bg-white/8 hover:text-white",
                    )}
                  >
                    <Icon className="size-[18px]" aria-hidden />
                    {label}
                  </Link>
                );
              })}
            </nav>
            {guest ? (
              <div className="mt-4 space-y-2 border-t border-white/12 px-2 pt-4 lg:mt-auto">
                <p className="pb-1 text-[13px] leading-relaxed text-white/70">See how well each job fits your resume.</p>
                <Button asChild variant="light" className="w-full">
                  <Link href="/register">Create account</Link>
                </Button>
                <Button asChild variant="ghost" className="w-full hover:bg-white/10">
                  <Link href={`/login?next=${encodeURIComponent(pathname)}`}>Log in</Link>
                </Button>
              </div>
            ) : (
            <div className="mt-4 flex items-center gap-3 border-t border-white/12 px-2 pt-4 lg:mt-auto">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{me.data?.name}</p>
                <p className="truncate text-xs text-white/60">{me.data?.email}</p>
              </div>
              <button type="button" onClick={logOut} aria-label="Log out" title="Log out" className="grid size-9 place-items-center rounded-lg text-white/70 hover:bg-white/10 hover:text-white">
                <LogOut className="size-[18px]" aria-hidden />
              </button>
            </div>
            )}
          </div>
        </div>
      </div>
      {/* "relative" keeps hidden, absolutely positioned labels from making the document longer. */}
      <main ref={content} onScroll={onScroll} id="content" tabIndex={-1} className="relative min-h-0 min-w-0 flex-1 overflow-y-auto outline-none print:overflow-visible">
        <div className="mx-auto w-full max-w-[1240px] px-4 py-7 sm:px-8 lg:py-10">
          {me.data && !me.data.email_verified && <VerifyEmailNotice email={me.data.email} />}
          {me.data || guest ? children : <Skeleton className="h-80" />}
        </div>
      </main>
    </div>
  );
}

/** Everything works without a confirmed address, except recovering the account by email. */
function VerifyEmailNotice({ email }: { email: string }) {
  const [hidden, setHidden] = useState(false);
  const options = useSignInOptions();
  const resend = useMutation({
    mutationFn: () => api<MessageResponse>("/auth/resend-verification", { method: "POST" }),
    onSuccess: (result) => toast.success(result.local_outbox ? "This development server stored the email in its outbox." : result.detail),
    onError: (error) => toast.error(errorMessage(error)),
  });
  // Without email no link was sent, so there is nothing that could be confirmed.
  if (hidden || !options.data?.email) return null;
  return (
    <div role="note" className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border bg-card px-5 py-3 text-sm">
      <p className="min-w-0 flex-1 basis-64">
        Please confirm <strong className="break-all">{email}</strong> with the link we sent, so that you can recover your account.
      </p>
      <div className="flex gap-1">
        <Button variant="ghost" size="sm" loading={resend.isPending} onClick={() => resend.mutate()}>
          Send again
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setHidden(true)}>
          Later
        </Button>
      </div>
    </div>
  );
}
