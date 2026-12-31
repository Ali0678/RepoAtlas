import http from "k6/http";
import { check, fail } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";
import exec from "k6/execution";

const fixture = JSON.parse(open(__ENV.LOAD_FIXTURE || "/fixture/config.json"));
if (fixture.origin !== "http://127.0.0.1:8016") {
  throw new Error(
    "The benchmark fixture must point to the dedicated local test API",
  );
}

const vus = Number(__ENV.LOAD_VUS || 10);
const duration = __ENV.LOAD_DURATION || "20s";
const mode = __ENV.LOAD_MODE || "mixed";
if (!["mixed", "gallery"].includes(mode)) {
  throw new Error("LOAD_MODE must be mixed or gallery");
}
const cycle =
  mode === "gallery"
    ? ["small", "large"]
    : [
        "status",
        "status",
        "status",
        "status",
        "status",
        "status",
        "status",
        "status",
        "small",
        "large",
      ];
const endpoints = {
  status: {
    latency: new Trend("status_latency", true),
    count: new Counter("status_requests"),
    errors: new Rate("status_errors"),
  },
  small: {
    latency: new Trend("small_graph_latency", true),
    count: new Counter("small_graph_requests"),
    errors: new Rate("small_graph_errors"),
  },
  large: {
    latency: new Trend("large_graph_latency", true),
    count: new Counter("large_graph_requests"),
    errors: new Rate("large_graph_errors"),
  },
};

export const options = {
  scenarios: {
    mixed: {
      executor: "constant-vus",
      vus,
      duration,
      gracefulStop: "10s",
    },
  },
  discardResponseBodies: true,
  summaryTrendStats: ["med", "p(95)", "p(99)", "max", "count"],
  thresholds: {
    ...(mode === "mixed" ? { status_errors: ["rate==0"] } : {}),
    small_graph_errors: ["rate==0"],
    large_graph_errors: ["rate==0"],
    checks: ["rate==1"],
  },
};

function get(snapshot, graph, readBody = false) {
  const base = mode === "gallery" ? "/api/v1/gallery" : "/api/v1/analyses";
  const path = `${base}/${snapshot.analysis_id}${graph ? "/graph" : ""}`;
  return http.get(fixture.origin + path, {
    headers:
      mode === "mixed"
        ? { Cookie: `repoatlas_session=${fixture.session}` }
        : {},
    responseType: readBody ? "text" : "none",
    redirects: 0,
    timeout: "10s",
    tags: { name: readBody ? "preflight" : graph ? "graph" : "status" },
  });
}

export function setup() {
  // Verify the session and real payloads; sample metrics only inside the load loop.
  for (const snapshot of Object.values(fixture.snapshots)) {
    if (mode === "mixed") {
      const status = get(snapshot, false, true);
      if (status.status !== 200 || status.json().status !== "complete") {
        fail("The benchmark session or snapshot is unavailable");
      }
    }
    const graph = get(snapshot, true, true);
    if (graph.status !== 200) fail("The benchmark graph is unavailable");
    const graphBody = graph.json();
    if (
      graphBody.repo.commitSha !== snapshot.commit ||
      graphBody.nodes.length !== snapshot.files ||
      graphBody.edges.length !== snapshot.edges
    ) {
      fail("The benchmark fixture does not match its pinned graph");
    }
  }
}

export default function () {
  // Stagger the starting slot so virtual users request different endpoints.
  const slot = (exec.vu.iterationInScenario + exec.vu.idInTest - 1) % 10;
  const key = cycle[slot % cycle.length];
  const snapshot =
    key === "status"
      ? fixture.snapshots[slot % 2 === 0 ? "small" : "large"]
      : fixture.snapshots[key];

  const response = get(snapshot, key !== "status");
  const success = check(response, {
    "HTTP 200": (result) => result.status === 200,
  });
  const metric = endpoints[key];
  metric.count.add(1);
  metric.errors.add(!success);
  metric.latency.add(response.timings.duration);
}

export function handleSummary(data) {
  const report = {
    workload: {
      vus,
      duration,
      mode,
      mix:
        mode === "gallery"
          ? "50% small graph / 50% large graph"
          : "80% status / 10% small graph / 10% large graph",
    },
    snapshots: fixture.snapshots,
    summary: data,
  };
  return {
    [__ENV.LOAD_REPORT || "/results/summary.json"]: JSON.stringify(
      report,
      null,
      2,
    ),
    stdout:
      JSON.stringify(
        {
          workload: report.workload,
          status: data.metrics.status_latency?.values,
          small: data.metrics.small_graph_latency?.values,
          large: data.metrics.large_graph_latency?.values,
          requests: data.metrics.iterations?.values,
          errorRate: data.metrics.http_req_failed?.values.rate,
        },
        null,
        2,
      ) + "\n",
  };
}
