import { test, expect, type Page } from "playwright/test";

const analysis = {
  analysis_id: "3b64fe94-cc78-4168-88c2-76d0cc0f7436",
  commit_sha: "a".repeat(40),
  status: "complete",
  stage: "complete",
  error: null,
};
const symbol = { id: "symbol", name: "helper", kind: "function", startLine: 1, endLine: 2 };
const helper = {
  id: "helper",
  label: "helpers.py",
  path: "src/helpers.py",
  cluster: "src",
  language: "python",
  loc: 20,
  complexity: 1,
  size: 5,
  symbols: [symbol],
};
const importer = { ...helper, id: "app", label: "app.py", path: "src/app.py", symbols: [] };
const graph = {
  repo: {
    owner: "example",
    name: "project",
    url: "https://github.com/example/project",
    commitSha: analysis.commit_sha,
    defaultBranch: "main",
  },
  nodes: [helper, importer],
  edges: [{ id: "edge", source: "app", target: "helper", weight: 1, kind: "import" }],
  clusters: [{ id: "src", name: "src", color: "#79b9a2", nodeCount: 2 }],
  stats: { totalFiles: 2, totalLoc: 40, totalSymbols: 1, languages: { python: 2 } },
};

async function stubApi(page: Page) {
  const headers = {
    "Access-Control-Allow-Origin": "http://127.0.0.1:3000",
    "Access-Control-Allow-Credentials": "true",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Access-Control-Allow-Headers": "content-type",
  };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (path.endsWith("/me"))
      return route.fulfill({
        headers,
        json: { id: "user", github_id: 1, login: "fixture", avatar_url: null },
      });
    if (path === "/api/v1/analyses") {
      expect(route.request().postDataJSON()).toEqual({
        repo_url: "https://github.com/example/project",
      });
      return route.fulfill({ status: 202, headers, json: analysis });
    }
    if (path.endsWith("/graph")) return route.fulfill({ headers, json: graph });
    if (path.endsWith("/files/helper"))
      return route.fulfill({
        headers,
        json: {
          ...helper,
          sizeBytes: 120,
          imports: [],
          symbols: [{ ...symbol, signature: "def helper():" }],
        },
      });
    if (path.endsWith(analysis.analysis_id)) return route.fulfill({ headers, json: analysis });
    return route.fulfill({ status: 404, headers });
  });
}

test.beforeEach(async ({ page }) => {
  await stubApi(page);
});

test("demo: submit a repository, open file details, and explore dependents", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page
    .getByRole("textbox", { name: /choose your territory/i })
    .fill("github.com/example/project");
  await page.getByRole("button", { name: /map repository/i }).click();
  await expect(page).toHaveURL(new RegExp(analysis.analysis_id));
  await expect(page.getByRole("heading", { name: "Graph Topology" })).toBeVisible();
  await expect(page.locator("canvas").first()).toBeVisible();
  await page.keyboard.press("Control+k");
  const search = page.getByRole("textbox", { name: "Search files and symbols" });
  await expect(search).toBeFocused();
  await search.fill("helpers.py");
  await expect(page.getByRole("status")).toHaveText("1 / 2 files");
  await page.getByRole("button", { name: "src/helpers.py" }).click();
  await expect(search).toHaveValue("");
  await expect(page.getByRole("status")).toHaveText("2 / 2 files");
  await expect(page.getByText("def helper():", { exact: true })).toBeVisible();
  await page.getByTitle("Analyze blast radius / dependents").click();
  await expect(page.getByText("Blast Radius Mode", { exact: true })).toBeVisible();
  await expect(page.getByText("Affected Files", { exact: true })).toBeVisible();
  await expect(page.getByText("app.py", { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the mobile sidebar, focus trap, and shortcuts fit the viewport", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(`/explore?analysis=${analysis.analysis_id}`);
  await expect(page.locator("canvas").first()).toBeVisible();
  await page.keyboard.press("Control+k");
  const dialog = page.getByRole("dialog", { name: "Repository sidebar" });
  await expect(dialog).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Search files and symbols" })).toBeFocused();
  const lastControl = dialog.getByRole("button").last();
  await lastControl.focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Close sidebar", exact: true })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(lastControl).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await page.keyboard.press("?");
  await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeVisible();
  await page.keyboard.press("Escape");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test("an anonymous visitor opens a gallery card and explores file details", async ({ page }) => {
  const headers = {
    "Access-Control-Allow-Origin": "http://127.0.0.1:3000",
    "Access-Control-Allow-Credentials": "true",
  };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/me")) return route.fulfill({ status: 401, headers });
    if (path === "/api/v1/gallery") {
      return route.fulfill({
        headers,
        json: [
          {
            analysisId: analysis.analysis_id,
            owner: "example",
            name: "project",
            commitSha: analysis.commit_sha,
            language: "Python",
            description: "A prepared repository map.",
          },
        ],
      });
    }
    if (path === `/api/v1/gallery/${analysis.analysis_id}/graph`)
      return route.fulfill({ headers, json: graph });
    if (path === `/api/v1/gallery/${analysis.analysis_id}/files/helper`)
      return route.fulfill({
        headers,
        json: {
          ...helper,
          sizeBytes: 120,
          imports: [],
          symbols: [{ ...symbol, signature: "def helper():" }],
        },
      });
    return route.fulfill({ status: 403, headers });
  });
  await page.goto("/");
  await page.getByRole("link", { name: /example\/project/ }).click();
  await expect(page).toHaveURL(new RegExp(`gallery=${analysis.analysis_id}`));
  await expect(page.locator("canvas").first()).toBeVisible();
  await page.getByRole("textbox", { name: "Search files and symbols" }).fill("helpers.py");
  await page.getByRole("button", { name: "src/helpers.py" }).click();
  await expect(page.getByText("def helper():", { exact: true })).toBeVisible();
  await page.getByTitle("Analyze blast radius / dependents").click();
  await expect(page.getByText("Affected Files", { exact: true })).toBeVisible();
});
