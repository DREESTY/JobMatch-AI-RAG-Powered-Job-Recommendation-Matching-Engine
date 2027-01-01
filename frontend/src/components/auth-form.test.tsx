import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import { mockApi, renderWithQuery } from "@/test/utils";

import { AuthForm, safeNextPath } from "./auth-form";

const replace = vi.fn();
const options = (google: boolean, google_setup_hint = false) => ({ "GET /api/auth/options": () => ({ body: { google, google_setup_hint, email: true } }) });
let search = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(search),
}));

beforeEach(() => {
  replace.mockClear();
  search = "";
});

async function fill(values: Record<string, string>) {
  for (const [label, value] of Object.entries(values)) await userEvent.type(screen.getByLabelText(label), value);
}

it("registers and continues with the resume upload", async () => {
  const calls = mockApi({ ...options(false), "POST /api/auth/register": () => ({ status: 201, body: { user: { id: 1, name: "Ada" } } }) });
  const { client } = renderWithQuery(<AuthForm mode="register" />);
  await fill({ Name: "Ada", Email: "ada@example.com", Password: "correct-horse" });
  await userEvent.click(screen.getByRole("button", { name: "Create account" }));
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/profile"));
  expect(calls.find((call) => call.method === "POST")?.json).toEqual({ name: "Ada", email: "ada@example.com", password: "correct-horse" });
  expect(client.getQueryData(["me"])).toMatchObject({ name: "Ada" });
});

it("validates before sending", async () => {
  const calls = mockApi({ ...options(false) });
  renderWithQuery(<AuthForm mode="register" />);
  await fill({ Email: "nope", Password: "short" });
  await userEvent.click(screen.getByRole("button", { name: "Create account" }));
  expect(screen.getByText("Enter your name.")).toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveAccessibleDescription("Enter a valid email address.");
  expect(screen.getByLabelText("Password")).toBeInvalid();
  expect(calls.filter((call) => call.method === "POST")).toHaveLength(0);
});

it("shows a rejected login and stays usable", async () => {
  mockApi({ ...options(false), "POST /api/auth/login": () => ({ status: 401, body: { detail: "Incorrect email or password.", code: "unauthorized" } }) });
  renderWithQuery(<AuthForm mode="login" />);
  await fill({ Email: "ada@example.com", Password: "wrong" });
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled();
  expect(replace).not.toHaveBeenCalled();
});

it("returns to the requested page, but never to another site", async () => {
  search = "next=%2Fjobs%2F7";
  mockApi({ ...options(false), "POST /api/auth/login": () => ({ body: { user: { id: 1 } } }) });
  renderWithQuery(<AuthForm mode="login" />);
  await fill({ Email: "ada@example.com", Password: "x" });
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/jobs/7"));
  for (const bad of ["https://evil.example", "//evil.example", "/\\evil.example", null]) expect(safeNextPath(bad)).toBeNull();
});

it.each(["login", "register"] as const)("offers Google next to email on the %s page", async (mode) => {
  search = "next=%2Fjobs%2F7";
  mockApi(options(true));
  renderWithQuery(<AuthForm mode={mode} />);
  expect(await screen.findByRole("link", { name: "Continue with Google" })).toHaveAttribute("href", "/api/auth/google/start?next=%2Fjobs%2F7");
  expect(screen.getByText("or continue with email")).toBeInTheDocument();
  expect(screen.getByLabelText("Password")).toBeInTheDocument();
});

it("tells the developer what is missing, and visitors of a public server nothing", async () => {
  mockApi(options(false, true));
  const { unmount } = renderWithQuery(<AuthForm mode="login" />);
  expect(await screen.findByRole("button", { name: "Continue with Google" })).toBeDisabled();
  expect(screen.getByText("GOOGLE_CLIENT_ID")).toBeInTheDocument();
  unmount();
  const calls = mockApi(options(false));
  renderWithQuery(<AuthForm mode="login" />);
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(screen.queryByText("Continue with Google")).not.toBeInTheDocument();
});

it("explains why signing in with Google failed", () => {
  search = "google=google_cancelled";
  mockApi(options(true));
  renderWithQuery(<AuthForm mode="login" />);
  expect(screen.getByRole("alert")).toHaveTextContent("You cancelled");
});

it("connects Google to an existing account only with its password", async () => {
  search = "google=connect";
  let correct = false;
  const calls = mockApi({
    "POST /api/auth/google/link": () =>
      correct ? { body: { user: { id: 1, name: "Ada" }, next: "/jobs" } } : { status: 403, body: { detail: "The password is incorrect.", code: "wrong_password" } },
  });
  renderWithQuery(<AuthForm mode="login" />);
  await fill({ "JobMatch AI password": "secret-1" });
  await userEvent.click(screen.getByRole("button", { name: "Connect and log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The password is incorrect.");
  correct = true;
  await userEvent.click(screen.getByRole("button", { name: "Connect and log in" }));
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/jobs"));
  expect(calls[1]?.json).toEqual({ password: "secret-1" });
});
