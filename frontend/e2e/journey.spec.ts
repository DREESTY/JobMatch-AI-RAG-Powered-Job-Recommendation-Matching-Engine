import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

const RESUME = path.join(__dirname, "fixtures", "sample-resume.pdf");
const PASSWORD = "correct-horse-battery";

/** With SCREENSHOTS=1 the images of the README are written while the tests run. */
async function screenshot(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  await page.getByRole("button", { name: "Close toast" }).evaluateAll((buttons) => buttons.forEach((button) => (button as HTMLElement).click()));
  const later = page.getByRole("button", { name: "Later", exact: true });
  if (await later.isVisible()) await later.click();
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(__dirname, "../../docs/screenshots", `${name}.png`) });
}

async function register(page: Page) {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Name").fill("Asha Rao");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/profile$/);
  return email;
}

async function uploadResume(page: Page) {
  await page.getByLabel("Choose your resume or drop it here").setInputFiles(RESUME);
  await expect(page.getByText("sample-resume.pdf")).toBeVisible();
}

/**
 * Without synchronised jobs, for example in CI, the test user imports some of their own.
 * Only this user sees them. Returns whether that was necessary.
 */
async function ensureJobs(page: Page): Promise<boolean> {
  const { active_jobs: open } = await (await page.request.get("/api/jobs/statistics")).json();
  if (open) return false;
  const buffer = readFileSync(path.join(__dirname, "fixtures", "jobs.csv"));
  const response = await page.request.post("/api/jobs/ingest", { multipart: { file: { name: "jobs.csv", mimeType: "text/csv", buffer } } });
  expect(await response.json()).toMatchObject({ created: 5 });
  return true;
}

test("from registration to recommendations, analysis and skill gaps", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText(/source code/i)).toHaveCount(0);
  await screenshot(page, "landing");
  const email = await register(page);

  // Resume upload fills the profile, which can be corrected.
  await uploadResume(page);
  await expect(page.getByLabel("Headline")).toHaveValue("Data Analyst");
  await expect(page.getByRole("button", { name: "Remove Tableau" })).toBeVisible();
  await page.getByLabel("Preferred locations").fill("India");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("You have unsaved changes.")).toBeHidden();
  await screenshot(page, "profile");

  const ownJobs = await ensureJobs(page);

  // Recommendations are ranked and lead with fitting jobs.
  await page.getByRole("button", { name: "Find my matches" }).click();
  await expect(page).toHaveURL(/\/recommendations$/);
  const cards = page.getByRole("article");
  await expect(cards.first()).toBeVisible();
  if (ownJobs) await expect(cards.first()).toContainText(/Analyst/);
  await screenshot(page, "recommendations");

  // Filters are applied and kept in the URL.
  await page.getByRole("button", { name: /^Filters/ }).click();
  await page.getByLabel("Category").selectOption("Analytics");
  await expect(page).toHaveURL(/category=Analytics/);
  await expect(page.getByText(/^\d+ recommendations?$/)).toBeVisible();

  // The detail page explains the score.
  await cards.first().getByRole("link", { name: /View details/ }).click();
  await expect(page.getByRole("heading", { name: "Match explanation" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "How the score is made" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Evidence from your resume" })).toBeVisible();
  await screenshot(page, "match-detail");
  if (process.env.SCREENSHOTS) {
    await page.getByRole("heading", { name: "Your skills against the job" }).scrollIntoViewIfNeeded();
    await page.mouse.wheel(0, 420);
    await screenshot(page, "match-evidence");
  }
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page).toHaveURL(/category=Analytics/);

  await page.getByRole("link", { name: "Skill gaps" }).click();
  await expect(page.getByRole("heading", { name: "Skills that would raise your scores the most" })).toBeVisible();
  await screenshot(page, "skill-gaps");

  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page.getByText("Average match score")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your best recent matches" })).toBeVisible();
  await screenshot(page, "dashboard");
  if (process.env.SCREENSHOTS) {
    await page.getByRole("heading", { name: "Jobs that are open now" }).evaluate((element) => element.scrollIntoView({ block: "start" }));
    await screenshot(page, "dashboard-jobs");
  }

  // Log out, and back in to the page that was requested.
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/skill-gaps");
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/skill-gaps$/);
});

test("natural-language search, own jobs and settings", async ({ page }) => {
  await register(page);
  await uploadResume(page);

  const ownJobs = await ensureJobs(page);
  await page.getByRole("link", { name: "Find jobs" }).click();
  await page.getByLabel("Search jobs").fill("data analyst internships requiring SQL and Python");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Understood as")).toBeVisible();
  await expect(page.getByRole("article").first()).toContainText(ownJobs ? "Data Analyst Intern" : /intern/i);
  await screenshot(page, "job-search");

  await page.getByRole("link", { name: "Add jobs" }).click();
  await page.getByRole("tab", { name: "Single job" }).click();
  await page.getByLabel("Title").fill("Retail Insights Analyst");
  await page.getByLabel("Company").fill("E2E Test Company");
  await page.getByLabel("Location").fill("Pune, India");
  await page.getByLabel("Description").fill("Build Tableau dashboards and write SQL queries for our retail stores. Python is a plus.");
  await page.getByRole("button", { name: "Add job", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Retail Insights Analyst", level: 1 })).toBeVisible();
  await expect(page.getByRole("img", { name: /Match score/ })).toBeVisible();
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete job" }).click();
  await expect(page).toHaveURL(/\/jobs$/);

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Location").fill("0.5");
  await page.getByRole("button", { name: "Save weights" }).click();
  await expect(page.getByRole("button", { name: "Restore defaults" })).toBeEnabled();
  await expect(page.getByRole("heading", { name: "Recommendation Ranking Priorities" })).toBeVisible();
  await expect(page.getByText("up to +10")).toBeVisible();
  await page.getByRole("heading", { name: "AI explanations" }).scrollIntoViewIfNeeded();
  await screenshot(page, "settings");
  await page.getByRole("button", { name: "Restore defaults" }).click();
  await expect(page.getByRole("button", { name: "Restore defaults" })).toBeDisabled();

  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByLabel("Confirm with your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Delete permanently" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("visitors see jobs or why there are none", async ({ page, request }) => {
  const { active_jobs: open } = await (await request.get("/api/jobs/statistics")).json();
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "Find jobs", level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();
  if (!open) {
    await expect(page.getByText(/No jobs have been synchronised yet/)).toBeVisible();
    await expect(page.getByRole("article")).toHaveCount(0);
    return;
  }
  const card = page.getByRole("article").first();
  await expect(card).toContainText(/Direct employer|Job board/);
  const apply = card.getByRole("link", { name: /^Apply/ });
  await expect(apply).toHaveAttribute("href", /^https?:\/\//);
  await expect(apply).toHaveAttribute("target", "_blank");
  await screenshot(page, "real-jobs");
  await card.getByRole("link", { name: /View details/ }).click();
  await expect(page.getByText("Last verified")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Job description" })).toBeVisible();
});

test("a forgotten password can be replaced once", async ({ page }) => {
  const email = await register(page);
  await expect(page.getByText(/Please confirm/)).toBeVisible();
  // Prints the last email of a development server, e.g. "docker compose exec -T backend python -m app.cli outbox".
  const outbox = process.env.E2E_OUTBOX_COMMAND;
  const lastLink = async (route: string) => {
    let link = "";
    // Emails are sent after the response, so the right one can take a moment.
    await expect(() => {
      const mail = execSync(outbox!, { encoding: "utf8", cwd: path.join(__dirname, "../..") });
      expect(mail).toContain(email);
      link = mail.match(new RegExp(`/${route}#token=[\\w-]+`))?.[0] ?? "";
      expect(link).not.toBe("");
    }).toPass({ timeout: 30_000 });
    return link;
  };
  if (outbox) {
    await page.goto(await lastLink("verify-email"));
    await expect(page.getByRole("heading", { name: "Email address confirmed" })).toBeVisible();
    await page.getByRole("link", { name: "Continue" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(page.getByText(/Please confirm/)).toBeHidden();
  }
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot password?" }).click();
  // The login page has a field named "Email" too.
  await expect(page.getByRole("heading", { name: "Forgot your password?" })).toBeVisible();
  await screenshot(page, "forgot-password");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await expect(page.getByText(/only sign in with Google have no password here/)).toBeVisible();
  if (!outbox) return;

  const link = await lastLink("reset-password");
  const replacement = "another-secret-42";
  await page.goto(link);
  await page.getByLabel("New password", { exact: true }).fill(replacement);
  await page.getByLabel("Repeat new password").fill(replacement);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("heading", { name: "Password changed" })).toBeVisible();
  // A second use is refused.
  await page.goto("/");
  await page.goto(link);
  await expect(page.getByRole("heading", { name: "This link does not work" })).toBeVisible();

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByText("Incorrect email or password.")).toBeVisible();
  await page.getByLabel("Password").fill(replacement);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/(dashboard|profile)$/);
});

test("problems are explained", async ({ page }) => {
  await register(page);
  await page.getByLabel("Choose your resume or drop it here").setInputFiles({ name: "broken.pdf", mimeType: "application/pdf", buffer: Buffer.from("not a pdf") });
  await expect(page.getByText(/does not look like a valid PDF/)).toBeVisible();
  await page.goto("/recommendations");
  await expect(page.getByRole("heading", { name: "Start with your resume" })).toBeVisible();
  await page.goto("/jobs/999999999");
  await expect(page.getByRole("heading", { name: "This job is not available" })).toBeVisible();
});

test("works on a phone without horizontal scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await register(page);
  await uploadResume(page);
  for (const [link, heading] of [["Find jobs", "Find jobs"], ["Settings", "Settings"], ["Dashboard", /Hello/]] as const) {
    await page.getByRole("button", { name: "Open menu" }).click();
    await page.getByRole("link", { name: link }).click();
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `overflow on ${link}`).toBeLessThanOrEqual(0);
  }
});

test("login and registration offer Google and email", async ({ page, request }) => {
  const options = await (await request.get("/api/auth/options")).json();
  for (const route of ["/login", "/register"]) {
    await page.goto(route);
    await expect(page.getByText("or continue with email")).toBeVisible();
    await expect(page.getByLabel("Password")).toBeVisible();
    if (options.google) await expect(page.getByRole("link", { name: "Continue with Google" })).toBeVisible();
    else await expect(page.getByRole("button", { name: "Continue with Google" })).toBeDisabled();
  }
  if (options.google) return;
  // Without credentials, the address leads back with an explanation instead of failing.
  await page.goto("/api/auth/google/start?next=/jobs");
  await expect(page).toHaveURL(/\/login\?google=google_not_configured$/);
  await expect(page.getByText("Sign-in with Google is not set up on this server.")).toBeVisible();
});

test("only the content scrolls, on every screen size", async ({ page }) => {
  await register(page);
  await uploadResume(page);
  await ensureJobs(page);
  await page.getByRole("button", { name: "Find my matches" }).click();
  await expect(page.getByRole("article").first()).toBeVisible();
  const main = page.locator("#content");
  const measure = () =>
    page.evaluate(() => {
      const content = document.querySelector("#content")!;
      const root = document.documentElement;
      return {
        top: Math.round(content.scrollTop),
        rest: Math.round(content.scrollHeight - content.clientHeight - content.scrollTop),
        page: [window.scrollY, root.scrollHeight - window.innerHeight, root.scrollWidth - window.innerWidth, content.scrollWidth - content.clientWidth],
      };
    });
  for (const [name, width, height] of [["desktop", 1360, 900], ["tablet", 820, 1180], ["mobile", 390, 844], ["small phone", 320, 640]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/dashboard");
    await expect(page.getByRole("heading", { name: "Skills that match" })).toBeVisible();
    const logo = page.getByRole("link", { name: "JobMatch AI" });
    const before = await logo.boundingBox();
    const box = (await main.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await expect(async () => {
      await page.mouse.wheel(0, 2000);
      const { rest } = await measure();
      expect(rest, name).toBeLessThanOrEqual(1);
    }).toPass();
    const { top, page: document } = await measure();
    expect(top, name).toBeGreaterThan(100);
    expect(document, `${name}: the document must not scroll`).toEqual([0, 0, 0, 0]);
    expect(await logo.boundingBox()).toEqual(before);
    // The end of the last card is on the screen.
    const last = (await main.locator("section").last().boundingBox())!;
    expect(last.y + last.height, name).toBeLessThanOrEqual(height);
  }
  // The next page starts at the top, "back" returns to the old position, and keys scroll.
  await page.setViewportSize({ width: 1360, height: 700 });
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Skills that match" })).toBeVisible();
  await page.keyboard.press("End");
  await expect.poll(async () => (await measure()).rest).toBeLessThanOrEqual(1);
  const position = (await measure()).top;
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  expect((await measure()).top).toBe(0);
  await page.goBack();
  await expect.poll(async () => Math.abs((await measure()).top - position)).toBeLessThanOrEqual(2);
});
