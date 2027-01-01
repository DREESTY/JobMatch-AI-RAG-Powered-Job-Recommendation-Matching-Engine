import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";

import { mockApi, renderWithQuery } from "@/test/utils";

import { ForgotPassword, ResetPassword, VerifyEmail } from "./account-recovery";

const TOKEN = "t".repeat(43);
const options = (email: boolean) => ({ "GET /api/auth/options": () => ({ body: { google: true, google_setup_hint: false, email } }) });
const invalid = () => ({ status: 400, body: { detail: "This link is invalid or has expired.", code: "invalid_token" } });

beforeEach(() => window.history.replaceState(null, "", `/#token=${TOKEN}`));

it("asks for a reset link and does not say whether the account exists", async () => {
  const detail = "If an account exists for this address, a link is on its way.";
  const calls = mockApi({ ...options(true), "POST /api/auth/forgot-password": () => ({ status: 202, body: { detail, local_outbox: true } }) });
  renderWithQuery(<ForgotPassword />);
  await userEvent.type(screen.getByLabelText("Email"), "nope");
  await userEvent.click(screen.getByRole("button", { name: "Send link" }));
  expect(screen.getByLabelText("Email")).toHaveAccessibleDescription("Enter a valid email address.");
  expect(calls.filter((call) => call.url.endsWith("forgot-password"))).toHaveLength(0);
  await userEvent.type(screen.getByLabelText("Email"), "@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Send link" }));
  expect(await screen.findByRole("status")).toHaveTextContent(detail);
  expect(screen.getByText(/no email provider/)).toBeInTheDocument();
});

it("explains when the server cannot send email", async () => {
  mockApi(options(false));
  renderWithQuery(<ForgotPassword />);
  expect(await screen.findByRole("heading", { name: "Password reset is not available yet" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("log in with Google instead");
  expect(screen.queryByLabelText("Email")).not.toBeInTheDocument();
});

it("changes the password and removes the used token from the address", async () => {
  const calls = mockApi({
    "GET /api/auth/verify-reset-token": () => ({ body: { detail: "ok", local_outbox: false } }),
    "POST /api/auth/reset-password": () => ({ body: { detail: "Changed.", local_outbox: false } }),
  });
  renderWithQuery(<ResetPassword />);
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0]?.headers["X-Reset-Token"]).toBe(TOKEN);
  expect(calls[0]?.url).not.toContain(TOKEN);

  const [first, second] = [screen.getByLabelText("New password"), screen.getByLabelText("Repeat new password")];
  await userEvent.type(first, "onlyletters");
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  expect(first).toHaveAccessibleDescription("Use letters together with digits or symbols.");
  await userEvent.type(first, "-42");
  await userEvent.type(second, "different");
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  expect(second).toHaveAccessibleDescription("The two passwords are different.");
  expect(calls).toHaveLength(1);
  await userEvent.clear(second);
  await userEvent.type(second, "onlyletters-42");
  await userEvent.click(screen.getByRole("button", { name: "Change password" }));
  expect(await screen.findByRole("heading", { name: "Password changed" })).toBeInTheDocument();
  expect(calls[1]?.json).toEqual({ token: TOKEN, new_password: "onlyletters-42" });
  expect(window.location.hash).toBe("");
});

it("offers a new link when the old one is used, expired or incomplete", async () => {
  mockApi({ "GET /api/auth/verify-reset-token": invalid });
  const { unmount } = renderWithQuery(<ResetPassword />);
  expect(await screen.findByRole("link", { name: "Request a new link" })).toHaveAttribute("href", "/forgot-password");
  unmount();
  window.history.replaceState(null, "", "/");
  renderWithQuery(<ResetPassword />);
  expect(await screen.findByRole("heading", { name: "This link does not work" })).toBeInTheDocument();
});

it("confirms an email address once", async () => {
  const calls = mockApi({ "POST /api/auth/verify-email": () => ({ body: { detail: "Confirmed.", local_outbox: false } }) });
  const { unmount } = renderWithQuery(<VerifyEmail />);
  expect(await screen.findByRole("heading", { name: "Email address confirmed" })).toBeInTheDocument();
  expect(calls.map((call) => call.json)).toEqual([{ token: TOKEN }]);
  unmount();
  mockApi({ "POST /api/auth/verify-email": invalid });
  renderWithQuery(<VerifyEmail />);
  expect(await screen.findByRole("heading", { name: "This link does not work" })).toBeInTheDocument();
});
