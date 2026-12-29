"use client";

import { usePathname } from "next/navigation";
import { useEffect, useLayoutEffect, useRef } from "react";

/** Address -> scroll position. A browser only remembers this for the document itself. */
const positions = new Map<string, number>();
const address = () => window.location.pathname + window.location.search;

/**
 * For the element that scrolls instead of the document. Does what a browser does for a
 * document: new pages start at the top, and "back" returns to the previous position.
 */
export function useScrollArea<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const pathname = usePathname();
  const wentBack = useRef(false);

  useEffect(() => {
    const onPopState = () => {
      wentBack.current = true;
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useLayoutEffect(() => {
    const area = ref.current;
    if (!area) return;
    const top = wentBack.current ? (positions.get(address()) ?? 0) : 0;
    wentBack.current = false;
    let frame = 0;
    let attempts = 0;
    const restore = () => {
      area.scrollTop = top;
      // Lists can need a moment until they are as long as before.
      if (Math.abs(area.scrollTop - top) > 1 && attempts++ < 30) frame = requestAnimationFrame(restore);
    };
    restore();
    // The keyboard scrolls the element that has the focus.
    if (!area.contains(document.activeElement)) area.focus({ preventScroll: true });
    return () => cancelAnimationFrame(frame);
  }, [pathname]);

  return { ref, onScroll: () => void positions.set(address(), ref.current?.scrollTop ?? 0) };
}
