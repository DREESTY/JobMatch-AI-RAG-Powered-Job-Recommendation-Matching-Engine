import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import SettingsPage from "@/app/(app)/settings/page";
import LandingPage from "@/app/page";
import { mockApi, renderWithQuery } from "@/test/utils";

const user = { id: 1, name: "A", email: "a@example.com", is_admin: false, email_verified: true, has_password: true, google_connected: false, created_at: "2026-01-01T00:00:00Z" };
const settings = {
  ai_explanations_enabled: true,
  ranking_weights: { semantic: 0.3, required_skills: 0.3, preferred_skills: 0.08, experience: 0.12, education: 0.06, location: 0.06, level: 0.08 },
  uses_default_weights: true,
  // Not the defaults, so that values written into the page would be noticed.
  ranking_priorities: { india_location: 12, experience_level: 7, employer_source: 0, freshness: 1.5 },
  llm_available: true,
  llm_status: "ready",
  llm_provider: "Google Gemini",
  llm_model: "gemini-x",
  llm_setting: null,
};
const routes = (me: object) => ({ "GET /api/auth/me": () => ({ body: me }), "GET /api/account/settings": () => ({ body: settings }) });

it("shows the ranking priorities of the server", async () => {
  mockApi(routes(user));
  renderWithQuery(<SettingsPage />);
  const heading = await screen.findByRole("heading", { name: "Recommendation Ranking Priorities" });
  expect(screen.getByText(/do not change your underlying skill-match score or represent your probability of getting hired/)).toBeInTheDocument();
  const items = within(heading.closest("section")!).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    expect.stringMatching(/^India locationup to \+12/),
    expect.stringMatching(/^Level and typeup to \+7/),
    expect.stringMatching(/^Employer sourcenot used/),
    expect.stringMatching(/^Freshnessup to \+1.5/),
  ]);
});

it("does not ask for a password that a Google account does not have", async () => {
  const calls = mockApi({
    ...routes({ ...user, has_password: false, google_connected: true }),
    "POST /api/account/delete": () => ({ status: 403, body: { detail: "Please sign in with Google again to confirm this.", code: "sign_in_again" } }),
  });
  renderWithQuery(<SettingsPage />);
  expect(await screen.findByText(/You sign in with Google, so there is no JobMatch AI password/)).toBeInTheDocument();
  expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveAttribute("readonly");
  await userEvent.click(screen.getByRole("button", { name: "Delete my account" }));
  await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
  expect(await screen.findByRole("link", { name: "Continue with Google" })).toHaveAttribute("href", "/api/auth/google/start?next=%2Fsettings");
  expect(calls.at(-1)?.json).toEqual({ password: "" });
});

it("has no link to the source code on the landing page", () => {
  mockApi(routes(user));
  renderWithQuery(<LandingPage />);
  expect(screen.queryByText(/source code/i)).not.toBeInTheDocument();
  expect(document.querySelector('a[href*="github.com"]')).toBeNull();
  expect(screen.getByRole("link", { name: "Create an account" })).toBeInTheDocument();
});
