import { expect, test, type Page } from "@playwright/test";
import { readKeys } from "./env";

// Two real rows from sklearn's breast_cancer dataset (the reference workload's 30 features).
const ROWS = [
  [17.99, 10.38, 122.8, 1001.0, 0.1184, 0.2776, 0.3001, 0.1471, 0.2419, 0.0787, 1.095, 0.9053, 8.589, 153.4, 0.0064, 0.049, 0.0537, 0.0159, 0.03, 0.0062, 25.38, 17.33, 184.6, 2019.0, 0.1622, 0.6656, 0.7119, 0.2654, 0.4601, 0.1189],
  [20.57, 17.77, 132.9, 1326.0, 0.0847, 0.0786, 0.0869, 0.0702, 0.1812, 0.0567, 0.5435, 0.7339, 3.398, 74.08, 0.0052, 0.0131, 0.0186, 0.0134, 0.0139, 0.0035, 24.99, 23.41, 158.8, 1956.0, 0.1238, 0.1866, 0.2416, 0.186, 0.275, 0.089],
];
const shot = (page: Page, name: string) => page.screenshot({ path: `e2e-output/screens/${name}.png`, fullPage: true });

async function signIn(page: Page, key: string, role: string) {
  if (await page.getByRole("button", { name: "Sign out" }).isVisible()) {
    await page.getByRole("button", { name: "Sign out" }).click();
  }
  await page.getByLabel("API key").fill(key);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("whoami")).toContainText(role);
}

async function openProject(page: Page, name: string) {
  await page.goto("/#/projects");
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

test.describe.configure({ mode: "serial" });

// Read lazily: the keys file is written by global-setup, after test collection.
let keys: ReturnType<typeof readKeys>;
let name: string;
test.beforeAll(() => {
  keys = readKeys();
  name = `E2E ${keys.org}`;
});

test("key entry rejects a bad key verbatim and shows /me for a good one", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("API key").fill("aegis_not-a-real-key");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("401invalid API key");

  await page.getByLabel("API key").fill(keys.admin);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("whoami")).toContainText("admin");
  expect(await page.evaluate(() => [sessionStorage.length, localStorage.getItem("aegis.apiKey")])).toEqual([1, null]);
});

test("admin creates a project; member is denied", async ({ page }) => {
  await page.goto("/");
  await signIn(page, keys.member, "member");
  await page.getByLabel("Slug").fill(`${keys.org}-denied`);
  await page.getByLabel("Name").fill("should not exist");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("403role 'member' cannot perform this action");

  await signIn(page, keys.admin, "admin");
  await page.getByLabel("Slug").fill(keys.org);
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("link", { name })).toBeVisible();
  await shot(page, "projects");
});

test("train → evaluate → release → approve (other user) → deploy staging → predict", async ({ page }) => {
  await page.goto("/");
  await signIn(page, keys.member, "member");
  await openProject(page, name);

  await page.getByRole("button", { name: "Train" }).click();
  await expect(page.getByTestId("model-version-row")).toHaveCount(1, { timeout: 120_000 });
  await page.getByTestId("model-version-row").getByRole("button", { name: "Evaluate" }).click();
  const evaluation = page.getByTestId("evaluation-row");
  await expect(evaluation).toContainText("gates passed", { timeout: 120_000 });
  await expect(evaluation).toContainText("accuracy");

  await evaluation.getByRole("button", { name: "Create release" }).click();
  const release = page.getByTestId("release-row");
  await expect(release).toHaveCount(1);
  const staging = release.getByTestId("release-staging");

  // Deploy before approval: the server refuses and the console shows why.
  await staging.getByRole("button", { name: "Deploy staging" }).click();
  await expect(page.getByRole("alert")).toHaveText("409release is not approved for staging");

  // Member cannot approve.
  await staging.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("alert")).toHaveText("403approver role required");
  await expect(staging).toContainText("not approved");

  await signIn(page, keys.approver, "approver");
  await openProject(page, name);
  await page.getByTestId("release-row").getByTestId("release-staging").getByRole("button", { name: "Approve" }).click();
  await expect(page.getByTestId("release-row").getByTestId("release-staging").getByText("approved", { exact: true })).toBeVisible();
  await expect(page.getByTestId("release-row").getByTestId("release-production")).toContainText("not approved");

  await signIn(page, keys.member, "member");
  await openProject(page, name);
  await page.getByTestId("release-row").getByTestId("release-staging").getByRole("button", { name: "Deploy staging" }).click();
  const dep = page.getByTestId("deployment-staging");
  await expect(dep).toContainText("ready", { timeout: 150_000 });
  await expect(dep).toContainText("r1");
  await expect(dep).toContainText("http://127.0.0.1:");

  await page.getByLabel(/^Rows/).fill(JSON.stringify(ROWS));
  await page.getByRole("button", { name: "Send" }).click();
  const result = page.getByTestId("predict-result");
  await expect(result).toContainText("Predictions");
  await expect(result).toContainText(/\[\s*\d+\s*,\s*\d+\s*\]/);
  await expect(result).toContainText(/\d+\.\d ms/);
  await shot(page, "project");
});

test("a failed gate blocks the release with a visible 409", async ({ page }) => {
  await page.goto("/");
  await signIn(page, keys.member, "member");
  await openProject(page, name);
  await page.getByLabel("C", { exact: true }).fill("0.000001");
  await page.getByRole("button", { name: "Train" }).click();
  await expect(page.getByTestId("model-version-row")).toHaveCount(2, { timeout: 120_000 });
  await page.getByTestId("model-version-row").first().getByRole("button", { name: "Evaluate" }).click();
  const failed = page.getByTestId("evaluation-row").filter({ hasText: "gates failed" });
  await expect(failed).toHaveCount(1, { timeout: 120_000 });
  await failed.getByRole("button", { name: "Create release" }).click();
  await expect(page.getByRole("alert")).toHaveText("409quality gates failed: min_accuracy");
  await expect(page.getByTestId("release-row")).toHaveCount(1);
});

test("audit log filters by outcome and shows denials", async ({ page }) => {
  await page.goto("/");
  await signIn(page, keys.admin, "admin");
  await page.getByRole("link", { name: "Audit log" }).click();
  await page.getByLabel("Outcome").selectOption("denied");
  const rows = page.locator("tbody tr");
  await expect(rows.first()).toBeVisible();
  await expect(rows.filter({ hasText: "release.approve" })).not.toHaveCount(0);
  for (const text of await rows.allInnerTexts()) expect(text).toContain("denied");
  await shot(page, "audit");
  await page.getByRole("button", { name: /Switch to (dark|light) theme/ }).click();
  await shot(page, "audit-other-theme");
});

test("approver cannot approve a release they created (separation of duties)", async ({ page }) => {
  await page.goto("/");
  await signIn(page, keys.approver, "approver");
  await openProject(page, name);
  await page.getByTestId("evaluation-row").filter({ hasText: "gates passed" }).getByRole("button", { name: "Create release" }).click();
  await expect(page.getByTestId("release-row")).toHaveCount(2);
  const own = page.getByTestId("release-row").first().getByTestId("release-production");
  await own.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("alert")).toHaveText("403separation of duties: creator cannot approve own release");
  await expect(own.getByText("not approved")).toBeVisible();
});
