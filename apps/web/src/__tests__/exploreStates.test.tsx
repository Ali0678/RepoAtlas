import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import ExplorePage from "@/app/explore/page";
import {
  getAnalysis,
  getCurrentUser,
  getGraph,
  openAnalysisEvents,
  submitAnalysis,
} from "@/lib/api";
import data from "@/mocks/mock-graph.json";
import type { components } from "@/types/api.generated";
import { useGraphStore } from "@/store/useGraphStore";

const navigation = vi.hoisted(() => ({ search: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(navigation.search),
  useRouter: () => ({ replace: navigation.replace, push: navigation.replace }),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getAnalysis: vi.fn(),
  getCurrentUser: vi.fn(),
  getGraph: vi.fn(),
  openAnalysisEvents: vi.fn(),
  submitAnalysis: vi.fn(),
}));
vi.mock("@/features/graph/components/GraphCanvas", () => ({
  GraphCanvas: () => <div>Graph ready</div>,
}));

const graph = data as unknown as components["schemas"]["RepoGraph"];
const complete = {
  analysis_id: "analysis-1",
  commit_sha: "a".repeat(40),
  stage: "complete",
  status: "complete",
  error: null,
};

function renderWorkspace() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ExplorePage />
    </QueryClientProvider>
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockReturnValue({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
  );
  navigation.search = "analysis=analysis-1";
  vi.mocked(getCurrentUser).mockResolvedValue({
    id: "user-1",
    github_id: 1,
    login: "fixture",
    avatar_url: null,
  });
  vi.mocked(getAnalysis).mockResolvedValue(complete);
  useGraphStore.setState(useGraphStore.getInitialState());
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows loading until the saved graph arrives", async () => {
  let resolve!: (value: typeof graph) => void;
  vi.mocked(getGraph).mockReturnValueOnce(
    new Promise((done) => {
      resolve = done;
    })
  );
  renderWorkspace();
  expect(screen.getByRole("status", { name: "Loading graph" })).toBeTruthy();
  await waitFor(() => expect(getGraph).toHaveBeenCalledOnce());
  resolve(graph);
  await screen.findByText("Graph ready");
});

it("recovers from a failed graph request through Retry", async () => {
  vi.mocked(getGraph).mockRejectedValueOnce(new Error("Offline")).mockResolvedValueOnce(graph);
  renderWorkspace();
  await screen.findByText("Offline");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("Graph ready");
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

it("shows an empty repository without creating a canvas", async () => {
  vi.mocked(getGraph).mockResolvedValueOnce({ ...graph, nodes: [] });
  renderWorkspace();
  await screen.findByRole("status", { name: "No files found" });
  expect(screen.queryByText("Graph ready")).toBeNull();
});

it("keeps signed-out users at the GitHub sign-in prompt", async () => {
  vi.mocked(getCurrentUser).mockResolvedValue(null);
  renderWorkspace();
  expect(
    (await screen.findByRole("link", { name: "Sign in with GitHub" })).getAttribute("href")
  ).toContain("/api/v1/auth/github/login");
  expect(getGraph).not.toHaveBeenCalled();
});

it("submits the repository and navigates with the analysis ID", async () => {
  navigation.search = "repo=https%3A%2F%2Fgithub.com%2Fpallets%2Fflask";
  vi.mocked(submitAnalysis).mockResolvedValue(complete);
  renderWorkspace();
  await waitFor(() =>
    expect(navigation.replace).toHaveBeenCalledWith(
      "/explore?analysis=analysis-1&repo=https%3A%2F%2Fgithub.com%2Fpallets%2Fflask"
    )
  );
  expect(submitAnalysis).toHaveBeenCalledOnce();
});

it("waits for completion and ignores progress from another analysis", async () => {
  vi.stubGlobal("EventSource", class {});
  vi.mocked(getAnalysis).mockResolvedValueOnce({
    ...complete,
    status: "running",
    stage: "scanning",
  });
  const source = Object.assign(new EventTarget(), { close: vi.fn() });
  vi.mocked(openAnalysisEvents).mockReturnValue(source as unknown as EventSource);
  vi.mocked(getGraph).mockResolvedValue(graph);
  renderWorkspace();
  await screen.findByText("Analyzing repository");
  await waitFor(() => expect(openAnalysisEvents).toHaveBeenCalledWith("analysis-1"));

  function emit(id: string, status: string, stage: string, message: string) {
    act(() =>
      source.dispatchEvent(
        new MessageEvent("progress", {
          data: JSON.stringify({ analysis_id: id, status, stage, message, percent: 60 }),
        })
      )
    );
  }
  emit("another-analysis", "complete", "complete", "Unrelated");
  expect(getGraph).not.toHaveBeenCalled();
  emit("analysis-1", "running", "parsing", "Reading source files.");
  await screen.findByText("Reading source files.");
  emit("analysis-1", "complete", "complete", "Analysis complete.");
  await screen.findByText("Graph ready");
  expect(source.close).toHaveBeenCalled();
});

it("opens a curated graph anonymously without polling or submitting an analysis", async () => {
  navigation.search = "gallery=analysis-1";
  vi.mocked(getCurrentUser).mockResolvedValue(null);
  vi.mocked(getGraph).mockResolvedValue(graph);
  renderWorkspace();
  await screen.findByText("Graph ready");
  expect(getGraph).toHaveBeenCalledWith("analysis-1", expect.anything(), true);
  expect(getCurrentUser).not.toHaveBeenCalled();
  expect(getAnalysis).not.toHaveBeenCalled();
  expect(submitAnalysis).not.toHaveBeenCalled();
  expect(openAnalysisEvents).not.toHaveBeenCalled();
  expect(screen.queryByText("Sign in to explore repositories")).toBeNull();
});
