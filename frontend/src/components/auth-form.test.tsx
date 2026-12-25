import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import { mockApi, renderWithQuery } from "@/test/utils";

import { AuthForm, safeNextPath } from "./auth-form";

const replace = vi.fn();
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
  const calls = mockApi({ "POST /api/auth/register": () => ({ status: 201, body: { user: { id: 1, name: "Ada" } } }) });
  const { client } = renderWithQuery(<AuthForm mode="register" />);
  await fill({ Name: "Ada", Email: "ada@example.com", Password: "correct-horse" });
  await userEvent.click(screen.getByRole("button", { name: "Create account" }));
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/profile"));
  expect(calls[0]?.json).toEqual({ name: "Ada", email: "ada@example.com", password: "correct-horse" });
  expect(client.getQueryData(["me"])).toMatchObject({ name: "Ada" });
});

it("validates before sending", async () => {
  const calls = mockApi({});
  renderWithQuery(<AuthForm mode="register" />);
  await fill({ Email: "nope", Password: "short" });
  await userEvent.click(screen.getByRole("button", { name: "Create account" }));
  expect(screen.getByText("Enter your name.")).toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveAccessibleDescription("Enter a valid email address.");
  expect(screen.getByLabelText("Password")).toBeInvalid();
  expect(calls).toHaveLength(0);
});

it("shows a rejected login and stays usable", async () => {
  mockApi({ "POST /api/auth/login": () => ({ status: 401, body: { detail: "Incorrect email or password.", code: "unauthorized" } }) });
  renderWithQuery(<AuthForm mode="login" />);
  await fill({ Email: "ada@example.com", Password: "wrong" });
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled();
  expect(replace).not.toHaveBeenCalled();
});

it("returns to the requested page, but never to another site", async () => {
  search = "next=%2Fjobs%2F7";
  mockApi({ "POST /api/auth/login": () => ({ body: { user: { id: 1 } } }) });
  renderWithQuery(<AuthForm mode="login" />);
  await fill({ Email: "ada@example.com", Password: "x" });
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/jobs/7"));
  for (const bad of ["https://evil.example", "//evil.example", "/\\evil.example", null]) expect(safeNextPath(bad)).toBeNull();
});
