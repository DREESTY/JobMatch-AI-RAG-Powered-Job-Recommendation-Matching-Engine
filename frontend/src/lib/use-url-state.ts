"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo } from "react";

import { toQueryString } from "./api";

/**
 * Keeps filters in the URL, so that they survive a visit to a detail page and can be
 * shared. Values equal to their default are left out. Changing anything other than the
 * page returns to page one.
 */
export function useUrlState<T extends Record<string, string>>(defaults: T) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const state = useMemo(() => {
    const values: Record<string, string> = { ...defaults };
    for (const key of Object.keys(defaults)) values[key] = params.get(key) ?? defaults[key]!;
    return values as T;
  }, [defaults, params]);

  const setState = useCallback(
    (changes: Partial<T>) => {
      const next: Record<string, string> = { ...state, ...changes };
      if (!("page" in changes) && "page" in next) next.page = "1";
      for (const key of Object.keys(next)) if (next[key] === defaults[key]) next[key] = "";
      router.replace(`${pathname}${toQueryString(next)}`, { scroll: "page" in changes });
    },
    [defaults, pathname, router, state],
  );

  return [state, setState] as const;
}
