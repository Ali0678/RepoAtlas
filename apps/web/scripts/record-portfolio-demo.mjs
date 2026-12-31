import { chromium } from "playwright";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const artifacts = path.join(root, "docs/artifacts");
const work = process.env.DEMO_WORK_DIR;
if (!work) throw new Error("Set DEMO_WORK_DIR to a temporary recording directory.");
const session = JSON.parse(await readFile(path.join(work, "session.json"), "utf8"));
if (session.origin !== "http://localhost:3000") {
  throw new Error("The synthetic demo session must belong to the isolated local frontend.");
}

const publicOrigin = "https://repoatlas-production-147429ef.up.railway.app";
const repository = process.env.DEMO_REPOSITORY || "https://github.com/pallets/click";
if (!/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/.test(repository)) {
  throw new Error("DEMO_REPOSITORY must be a public GitHub repository URL.");
}

const viewport = { width: 1600, height: 824 };
const scenes = [];

async function record(browser, label, origin, action) {
  const dir = path.join(work, label);
  await mkdir(dir, { recursive: true });
  const context = await browser.newContext({
    viewport,
    recordVideo: { dir, size: viewport },
    baseURL: origin,
  });
  if (label === "local") {
    await context.addCookies([
      {
        name: "repoatlas_session",
        value: session.session,
        url: session.origin,
        httpOnly: true,
        sameSite: "Lax",
      },
    ]);
  }

  const page = await context.newPage();
  const started = performance.now();
  const video = page.video();
  if (!video) throw new Error("The recording context did not start a video");

  const scene = async (title, caption, seconds, perform) => {
    const start = (performance.now() - started) / 1000;
    await perform();
    const end = (performance.now() - started) / 1000;
    scenes.push({ label, start, end, seconds, title, caption });
    console.log(`${title}: ${(end - start).toFixed(1)} seconds captured`);
  };

  try {
    await action(page, scene);
  } finally {
    await context.close();
    await rename(await video.path(), path.join(work, `${label}.webm`));
  }
}

const browser = await chromium.launch({
  headless: true,
  args: ["--enable-unsafe-swiftshader"],
});

try {
  await record(browser, "public", publicOrigin, async (page, scene) => {
    await page.goto("/");
    await page.getByRole("heading", { name: /every codebase/i }).waitFor();
    const gallery = page.getByRole("link", { name: /fastapi\/full-stack-fastapi-template/ });
    await gallery.waitFor({ state: "attached", timeout: 30_000 });

    await scene(
      "RepoAtlas",
      "Interactive dependency maps for public GitHub repositories.",
      6,
      async () => {
        await page.waitForTimeout(5000);
      }
    );

    await scene(
      "Public gallery",
      "Six prepared repository snapshots. No sign-in needed.",
      6,
      async () => {
        await page.getByRole("link", { name: "The collection" }).click();
        await page.waitForTimeout(4500);
      }
    );

    await scene(
      "Explore the graph",
      "152 files and 373 dependency edges in the FastAPI template.",
      10,
      async () => {
        await gallery.click();
        await page.getByRole("heading", { name: "Graph Topology" }).waitFor({ timeout: 30_000 });
        await page.locator("canvas").first().waitFor();
        await page.getByText("152 nodes", { exact: true }).waitFor();
        await page.getByText("373", { exact: true }).waitFor();
        await page.waitForTimeout(5000);
        await page.screenshot({
          path: path.join(artifacts, "repoatlas-demo-poster.jpg"),
          type: "jpeg",
          quality: 88,
        });
      }
    );

    await scene(
      "Complexity heatmap",
      "Find complex files and switch back to architectural clusters.",
      6,
      async () => {
        await page.getByRole("button", { name: "Complexity", exact: true }).click();
        await page.getByTitle("Show color legend").click();
        await page.waitForTimeout(4200);
        await page.getByTitle("Hide color legend").click();
      }
    );

    await scene(
      "Search and inspect",
      "Find a source file, then inspect its symbols and import relationships.",
      10,
      async () => {
        await page.getByRole("button", { name: "Cluster", exact: true }).click();
        const search = page.getByRole("textbox", { name: "Search files and symbols" });
        await search.pressSequentially("backend/app/core/config.py", { delay: 40 });
        await page.waitForTimeout(1000);
        await page.getByRole("button", { name: "backend/app/core/config.py" }).click();
        await page.getByRole("heading", { name: "config.py", exact: true }).waitFor();
        await page.waitForTimeout(5000);
      }
    );

    await scene(
      "Trace change impact",
      "Reverse BFS highlights the direct and indirect dependents.",
      8,
      async () => {
        await page.getByTitle("Analyze blast radius / dependents").click();
        await page.getByText("Blast Radius Mode", { exact: true }).waitFor();
        await page.getByRole("button", { name: "1 Hop", exact: true }).click();
        await page.waitForTimeout(2700);
        await page.getByRole("button", { name: "2 Hops", exact: true }).click();
        await page.waitForTimeout(4200);
      }
    );
  });

  await record(browser, "local", session.origin, async (page, scene) => {
    await page.goto("/");
    const profile = await page.request.get("http://localhost:8000/api/v1/me");
    if (profile.status() !== 200) throw new Error("The synthetic local session is invalid");
    const input = page.getByRole("textbox", { name: /choose your territory/i });
    await input.waitFor();

    await scene(
      "Analyze a repository",
      "Local demo with a synthetic sign-in and real GitHub ingestion.",
      8,
      async () => {
        const submitted = page.waitForResponse(
          (response) =>
            new URL(response.url()).pathname === "/api/v1/analyses" &&
            response.request().method() === "POST",
          { timeout: 45_000 }
        );
        await input.pressSequentially(repository, { delay: 25 });
        await page.getByRole("button", { name: /map repository/i }).click();
        const response = await submitted;
        if (response.status() !== 202) {
          throw new Error(`Expected a newly queued analysis, received HTTP ${response.status()}`);
        }
        await page
          .getByRole("heading", { name: "Analyzing repository" })
          .waitFor({ timeout: 15_000 });
        await page.waitForTimeout(800);
      }
    );

    await scene(
      "From queued job to map",
      "ARQ processes the pinned commit. The explorer loads the saved graph.",
      6,
      async () => {
        await page.getByRole("heading", { name: "Graph Topology" }).waitFor({ timeout: 90_000 });
        await page.locator("canvas").first().waitFor();
        await page.waitForTimeout(5000);
      }
    );
  });
} finally {
  await browser.close();
}

await writeFile(path.join(work, "scenes.json"), JSON.stringify(scenes, null, 2));
const { renderDemo } = await import("./render-portfolio-demo.mjs");
await renderDemo(work, artifacts, scenes);
