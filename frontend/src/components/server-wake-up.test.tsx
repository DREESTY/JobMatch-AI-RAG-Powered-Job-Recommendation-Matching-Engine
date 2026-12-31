import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ServerWakeUp } from "./server-wake-up";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("explains a sleeping server and disappears when it answers", async () => {
  let answer: (response: Response) => void = () => undefined;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))));
  render(<QueryClientProvider client={new QueryClient()}><ServerWakeUp /></QueryClientProvider>);
  expect(screen.queryByRole("status")).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(screen.getByRole("status")).toHaveTextContent("waking up");
  answer(new Response('{"status":"ok"}', { status: 200 }));
  await act(() => vi.advanceTimersByTimeAsync(10));
  expect(screen.queryByRole("status")).toBeNull();
});
