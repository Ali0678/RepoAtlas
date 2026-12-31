import { expect, it } from "vitest";
import { createGraphologyFromRepo, layoutSettings } from "../features/graph/lib/graphologyAdapter";
import type { RepoGraph } from "../types/graph";

const data: RepoGraph = {
  repo: { owner: "org", name: "repo", url: "", commitSha: "a", defaultBranch: "main" },
  nodes: ["app", "config", "standalone"].map((id) => ({
    id,
    label: id,
    path: id + ".py",
    cluster: "src",
    language: "python",
    loc: 10,
    size: 4,
    complexity: 1,
    symbols: [],
  })),
  edges: [{ id: "e", source: "app", target: "config", weight: 1 }],
  clusters: [],
  stats: { totalFiles: 3, totalLoc: 30, totalSymbols: 0, languages: { python: 3 } },
};

it("keeps isolated files and renders single imports at a visible width", () => {
  const graph = createGraphologyFromRepo(data);
  expect(graph.degree("standalone")).toBe(0);
  expect(graph.outNeighbors("app")).toEqual(["config"]);
  expect(graph.getEdgeAttribute("app", "config", "size")).toBeGreaterThanOrEqual(1);
});

it("starts the same snapshot at stable, distinct positions", () => {
  const positions = () => createGraphologyFromRepo(data).mapNodes((_, n) => [n.x, n.y]);
  expect(positions()).toEqual(positions());
  expect(new Set(positions().map(([x, y]) => [x, y].join(","))).size).toBe(3);
});

it("uses radius-aware repulsion for typical graphs and scales up for large ones", () => {
  expect(layoutSettings(152)).toMatchObject({ barnesHutOptimize: false, adjustSizes: true });
  expect(layoutSettings(5000).barnesHutOptimize).toBe(true);
});
