import { expect, test, type Page } from "playwright/test";

type ObservedProgress = { analysis_id: string; status: string; percent: number | null };

const origin = "http://127.0.0.1:8015";
const repo = "https://github.com/repoatlas-fixture/workspace";

test.beforeEach(async ({ page }) => {
  await page.route(/^https?:\/\/(?!127\.0\.0\.1:8015(?:\/|$))/, (route) => route.abort());
});

async function exploreDependencies(page: Page) {
  await expect(page.getByRole("heading", { name: "Graph Topology" })).toBeVisible();
  await expect(page.locator("canvas").first()).toBeVisible();
  await expect(page.getByText("5 nodes", { exact: true })).toBeVisible();

  const search = page.getByRole("textbox", { name: "Search files and symbols" });
  await search.fill("backend/app/config.py");
  await expect(page.getByRole("status")).toHaveText("1 / 5 files");
  await page.getByRole("button", { name: "backend/app/config.py" }).click();
  await expect(page.getByRole("status")).toHaveText("5 / 5 files");
  await expect(page.getByText("def settings():", { exact: true })).toBeVisible();

  await page.getByTitle("Analyze blast radius / dependents").click();
  await expect(page.getByText("Blast Radius Mode", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "1 Hop", exact: true }).click();
  await expect(page.getByRole("button", { name: /backend\/app\/service.py/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /backend\/app\/main.py/ })).toHaveCount(0);
  await page.getByRole("button", { name: "2 Hops", exact: true }).click();
  await expect(page.getByRole("button", { name: /backend\/app\/main.py/ })).toBeVisible();
  await page.getByRole("button", { name: /backend\/app\/main.py/ }).click();
  await expect(page.getByRole("heading", { name: "main.py", exact: true })).toBeVisible();
  await expect(page.getByText("Blast Radius Mode", { exact: true })).toHaveCount(0);
}

test("anonymous gallery reads a real worker-produced graph and file details", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByRole("link", { name: /repoatlas-fixture\/gallery/ }).click();
  await expect(page).toHaveURL(/gallery=/);
  await exploreDependencies(page);
  const id = new URL(page.url()).searchParams.get("gallery")!;
  expect((await page.request.get(`/api/v1/analyses/${id}/graph`)).status()).toBe(401);
  const graph = await (await page.request.get(`/api/v1/gallery/${id}/graph`)).json();
  expect(graph.edges).toHaveLength(3);
  expect(graph.nodes.map((node: { path: string }) => node.path)).not.toContain("later.py");
  expect(errors).toEqual([]);
});

test("OAuth return, submission, SSE, reload, deduplication and logout", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  // Observe actual SSE messages without replacing the network connection.
  await page.addInitScript(() => {
    const progress: ObservedProgress[] = [];
    Object.assign(window, { observedAnalysisProgress: progress });
    const NativeEventSource = window.EventSource;
    window.EventSource = class extends NativeEventSource {
      constructor(url: string | URL, options?: EventSourceInit) {
        super(url, options);
        this.addEventListener("progress", (event: MessageEvent<string>) => {
          progress.push(JSON.parse(event.data));
        });
      }
    };
  });

  // Replace only the external authorization screen. State and cookies are verified
  // by RepoAtlas's actual OAuth callback.
  await page.route("**/api/v1/auth/github/login", async (route) => {
    const login = await route.fetch({ maxRedirects: 0 });
    expect(login.status()).toBe(302);
    const authorization = new URL(login.headers().location);
    expect(authorization.origin).toBe("https://github.com");
    expect(authorization.pathname).toBe("/login/oauth/authorize");
    const query = authorization.searchParams;
    expect(query.get("client_id")).toBe("fixture");
    expect(query.get("redirect_uri")).toBe(`${origin}/api/v1/auth/github/callback`);
    expect(query.get("code_challenge_method")).toBe("S256");
    const callback = new URL(query.get("redirect_uri")!);
    callback.searchParams.set("state", query.get("state")!);
    callback.searchParams.set("code", "fixture-code");
    await route.fulfill({
      response: login,
      headers: { ...login.headers(), location: callback.toString() },
    });
  });

  await page.goto("/");
  await page.getByRole("textbox", { name: /choose your territory/i }).fill(repo);
  await page.getByRole("button", { name: /map repository/i }).click();
  const signIn = page.getByRole("link", { name: "Sign in with GitHub" });
  await expect(signIn).toBeVisible();

  const submission = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/analyses" &&
      response.request().method() === "POST"
  );
  const events = page.waitForResponse((response) =>
    /\/analyses\/[^/]+\/events$/.test(response.url())
  );
  await signIn.click();
  const first = await submission;
  expect(first.status()).toBe(202);
  const analysis = await first.json();
  expect(analysis.status).toBe("queued");
  const eventStream = await events;
  expect(eventStream.status()).toBe(200);
  expect(eventStream.headers()["content-type"]).toContain("text/event-stream");
  await expect(page).toHaveURL(new RegExp(analysis.analysis_id));
  await exploreDependencies(page);
  const messages = await page.evaluate(
    () => (Reflect.get(window, "observedAnalysisProgress") ?? []) as ObservedProgress[]
  );
  expect(messages).toContainEqual(
    expect.objectContaining({
      analysis_id: analysis.analysis_id,
      status: "complete",
      percent: 100,
    })
  );
  expect(messages.some((event) => event.status === "queued" || event.status === "running")).toBe(
    true
  );

  const base = `/api/v1/analyses/${analysis.analysis_id}`;
  const status = await (await page.request.get(base)).json();
  expect(status.status).toBe("complete");
  const graph = await (await page.request.get(`${base}/graph`)).json();
  expect(graph.repo.commitSha).toBe(analysis.commit_sha);
  expect(graph.nodes).toHaveLength(5);
  expect(graph.edges).toHaveLength(3);
  expect(graph.nodes.map((node: { path: string }) => node.path)).not.toContain("later.py");
  expect((await page.request.get(`/api/v1/gallery/${analysis.analysis_id}/graph`)).status()).toBe(
    404
  );

  await page.reload();
  await expect(page.getByRole("heading", { name: "Graph Topology" })).toBeVisible();
  const repeat = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/analyses" &&
      response.request().method() === "POST"
  );
  await page.getByRole("button", { name: "Analyze", exact: true }).click();
  const cached = await repeat;
  expect(cached.status()).toBe(200);
  expect((await cached.json()).analysis_id).toBe(analysis.analysis_id);

  const logout = await page.request.post("/api/v1/auth/logout", { headers: { origin } });
  expect(logout.status()).toBe(204);
  await page.reload();
  await expect(signIn).toBeVisible();
  expect((await page.request.get(`${base}/graph`)).status()).toBe(401);
  expect(errors).toEqual([]);
});
