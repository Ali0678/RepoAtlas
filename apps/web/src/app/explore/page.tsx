"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import { Panel, PanelHeader, PanelContent } from "@/components/Panel";
import { GraphBoundary } from "@/features/graph/components/GraphBoundary";
import { GraphLoadingState } from "@/features/graph/components/GraphLoadingState";
import { GraphErrorState } from "@/features/graph/components/GraphErrorState";
import { GraphEmptyState } from "@/features/graph/components/GraphEmptyState";
import { ShortcutsModal } from "@/features/graph/components/ShortcutsModal";
import { DetailsPanel } from "@/features/graph/components/DetailsPanel";
import { SearchFilterBar } from "@/features/graph/components/SearchFilterBar";
import { ImpactPanel } from "@/features/impact/components/ImpactPanel";
import { ColorModeSelector } from "@/features/graph/components/ColorModeSelector";
import { useGraphKeyboardShortcuts } from "@/features/graph/hooks/useGraphKeyboardShortcuts";
import { computeMatchingNodeIds } from "@/features/graph/lib/graphFilters";
import { useGraphStore } from "@/store/useGraphStore";
import { ApiError, oauthReturnKey, signInUrl } from "@/lib/api";
import {
  useAnalysis,
  useFileDetail,
  useGraph,
  useSession,
  useSubmitAnalysis,
} from "@/lib/analysisQueries";
import { validateGitHubUrl } from "@/lib/validation";
import type { GraphNode } from "@/types/graph";
import type Sigma from "sigma";

// Sigma reads WebGL globals on import, so even its module must stay in the browser.
const GraphCanvas = dynamic(
  () => import("@/features/graph/components/GraphCanvas").then((module) => module.GraphCanvas),
  { ssr: false, loading: () => <GraphLoadingState /> }
);

function ExploreContent({
  analysisId,
  repoUrl,
  gallery,
}: {
  analysisId: string;
  repoUrl: string;
  gallery: boolean;
}) {
  const router = useRouter();
  const session = useSession(!gallery);
  const submit = useSubmitAnalysis();
  const [inputUrl, setInputUrl] = React.useState(repoUrl);
  const [inputError, setInputError] = React.useState<string | null>(null);
  const [showShortcuts, setShowShortcuts] = React.useState(false);
  const [canvasVersion, setCanvasVersion] = React.useState(0);
  const autoSubmitted = React.useRef(false);
  const { status, progress } = useAnalysis(analysisId, !gallery && Boolean(session.data));
  const analysisStatus = gallery ? "complete" : (progress?.status ?? status.data?.status);
  const graphRequest = useGraph(
    analysisId,
    gallery || (Boolean(session.data) && analysisStatus === "complete"),
    gallery
  );
  const graph =
    (gallery || session.data) && analysisStatus === "complete" ? graphRequest.data : undefined;
  const needsSignIn =
    !gallery &&
    (session.data === null ||
      [submit.error, status.error, graphRequest.error].some(
        (error) => error instanceof ApiError && error.status === 401
      ));
  const isLoading = gallery
    ? graphRequest.isPending
    : session.isPending ||
      submit.isPending ||
      Boolean(
        analysisId &&
        (status.isPending || (analysisStatus === "complete" && graphRequest.isPending))
      );

  const { mutate } = submit;
  const startAnalysis = React.useCallback(
    (url: string) => {
      const validation = validateGitHubUrl(url);
      if (!validation.data) {
        setInputError(validation.error ?? "Enter a GitHub repository URL.");
        return;
      }
      setInputError(null);
      const cleanUrl = validation.data.cleanUrl;
      if (gallery || !session.data) {
        router.push(`/explore?${new URLSearchParams({ repo: cleanUrl })}`);
        return;
      }
      mutate(cleanUrl, {
        onSuccess: (analysis) => {
          const params = new URLSearchParams({ analysis: analysis.analysis_id, repo: cleanUrl });
          router.replace(`/explore?${params}`);
        },
      });
    },
    [gallery, mutate, router, session.data]
  );

  React.useEffect(() => {
    if (!session.data || analysisId || !repoUrl || autoSubmitted.current) return;
    autoSubmitted.current = true;
    startAnalysis(repoUrl);
  }, [analysisId, repoUrl, session.data, startAnalysis]);

  React.useEffect(() => {
    const store = useGraphStore.getState();
    store.clearSelection();
    store.resetHover();
    store.clearFilters();
    store.clearImpactMode();
  }, [analysisId]);

  function rememberSignInDestination() {
    const validation = validateGitHubUrl(inputUrl);
    const params = new URLSearchParams();
    if (analysisId) params.set("analysis", analysisId);
    if (validation.data) params.set("repo", validation.data.cleanUrl);
    try {
      sessionStorage.setItem(oauthReturnKey, params.toString());
    } catch {
      // The session can still start when browser storage is unavailable.
    }
  }

  const sigmaRef = React.useRef<Sigma | null>(null);
  const focusSearch = React.useCallback(() => {
    const search = document.getElementById("graph-search") as HTMLInputElement | null;
    if (!search) return;
    if (search.getClientRects().length === 0) {
      document.querySelector<HTMLButtonElement>('[aria-controls="workspace-sidebar"]')?.click();
    }
    requestAnimationFrame(() => {
      search.focus();
      search.select();
    });
  }, []);

  const selectedNodeId = useGraphStore((s) => s.selectedNodeId);
  const clearSelection = useGraphStore((s) => s.clearSelection);
  const setSelectedNodeId = useGraphStore((s) => s.setSelectedNodeId);

  const searchQuery = useGraphStore((s) => s.searchQuery);
  const clusterFilter = useGraphStore((s) => s.clusterFilter);
  const languageFilter = useGraphStore((s) => s.languageFilter);
  const setMatchingNodeIds = useGraphStore((s) => s.setMatchingNodeIds);

  const impactTargetId = useGraphStore((s) => s.impactTargetId);
  const setImpactTarget = useGraphStore((s) => s.setImpactTarget);
  const clearImpactMode = useGraphStore((s) => s.clearImpactMode);

  const handleEscape = React.useCallback(() => {
    if (impactTargetId) clearImpactMode();
    else if (selectedNodeId) clearSelection();
  }, [impactTargetId, selectedNodeId, clearImpactMode, clearSelection]);

  const handleToggleShortcuts = React.useCallback(() => {
    setShowShortcuts((prev) => !prev);
  }, []);

  // Wire all keyboard shortcuts
  useGraphKeyboardShortcuts({
    sigmaRef,
    onFocusSearch: focusSearch,
    onToggleShortcuts: handleToggleShortcuts,
    onEscape: handleEscape,
  });

  // Derived: match set is a pure function of nodes + filters
  const matchingNodeIds = React.useMemo(
    () =>
      computeMatchingNodeIds(graph?.nodes ?? [], {
        query: searchQuery,
        clusters: clusterFilter,
        languages: languageFilter,
      }),
    [graph, searchQuery, clusterFilter, languageFilter]
  );

  React.useEffect(() => {
    setMatchingNodeIds(matchingNodeIds);
  }, [matchingNodeIds, setMatchingNodeIds]);

  const selectedNode: GraphNode | undefined = React.useMemo(() => {
    if (!graph || !selectedNodeId) return undefined;
    return graph.nodes.find((n) => n.id === selectedNodeId);
  }, [graph, selectedNodeId]);

  const handleSelectNode = React.useCallback(
    (nodeId: string) => {
      if (!graph) return;
      const neighbors = graph.edges
        .filter((e) => e.source === nodeId || e.target === nodeId)
        .map((e) => (e.source === nodeId ? e.target : e.source));
      setSelectedNodeId(nodeId, neighbors);
    },
    [graph, setSelectedNodeId]
  );

  const detail = useFileDetail(analysisId, selectedNode?.id ?? "", Boolean(graph), gallery);

  const canvasContent = (() => {
    if (needsSignIn) {
      return (
        <div className="grid h-full place-content-center gap-4 p-6 text-center">
          <h1 className="text-xl">Sign in to explore repositories</h1>
          <a href={signInUrl} onClick={rememberSignInDestination} className="text-accent underline">
            Sign in with GitHub
          </a>
        </div>
      );
    }
    if (!gallery && session.isError) {
      return (
        <GraphErrorState message={session.error.message} onRetry={() => void session.refetch()} />
      );
    }
    if (submit.isError) {
      return (
        <GraphErrorState message={submit.error.message} onRetry={() => startAnalysis(inputUrl)} />
      );
    }
    if (submit.isPending) {
      return <GraphLoadingState />;
    }
    if (analysisId && status.isError && !analysisStatus) {
      return (
        <GraphErrorState message={status.error.message} onRetry={() => void status.refetch()} />
      );
    }
    if (analysisStatus === "failed") {
      return (
        <GraphErrorState message={progress?.message ?? status.data?.error ?? "Analysis failed."} />
      );
    }
    if (analysisStatus === "queued" || analysisStatus === "running") {
      return (
        <div className="grid h-full place-content-center gap-3 p-6 text-center">
          <div role="status" aria-live="polite">
            <h1 className="text-xl">Analyzing repository</h1>
            <p className="mt-2 text-text-muted">
              {progress?.message ?? status.data?.stage ?? "Queued"}
            </p>
          </div>
          <progress
            aria-label="Analysis progress"
            max={100}
            value={progress?.percent ?? undefined}
          />
        </div>
      );
    }
    if (graphRequest.isError) {
      return (
        <GraphErrorState
          message={graphRequest.error.message}
          onRetry={() => void graphRequest.refetch()}
        />
      );
    }
    if (isLoading) return <GraphLoadingState />;
    if (!analysisId) {
      return (
        <div className="grid h-full place-content-center p-6 text-center">
          Enter a public GitHub repository URL to begin.
        </div>
      );
    }
    if (!graph || graph.nodes.length === 0) return <GraphEmptyState />;
    return (
      <>
        <GraphBoundary
          key={canvasVersion}
          onRetry={() => setCanvasVersion((version) => version + 1)}
        >
          <GraphCanvas data={graph} sigmaRef={sigmaRef} />
        </GraphBoundary>

        <div className="atlas-map-stamp">
          <span>REPOSITORY SURVEY</span>
          <strong>
            {graph.repo.owner}/{graph.repo.name}
          </strong>
          <span>
            {graph.nodes.length} FILES · {graph.clusters.length} TERRITORIES
          </span>
        </div>

        {/* Floating Color Mode Selector & Adaptive Legend */}
        <div className="absolute top-4 right-4 z-20">
          <ColorModeSelector graph={graph} />
        </div>

        {/* ? shortcut hint */}
        <button
          type="button"
          onClick={() => setShowShortcuts(true)}
          title="Keyboard shortcuts (?)"
          className="absolute top-16 right-4 z-20 flex h-7 w-7 items-center justify-center rounded-md bg-surface-panel/90 border border-border-subtle text-text-muted hover:text-text-primary hover:bg-surface-elevated text-xs font-mono transition-colors cursor-pointer shadow"
        >
          ?
        </button>
      </>
    );
  })();

  return (
    <>
      {showShortcuts && <ShortcutsModal onClose={() => setShowShortcuts(false)} />}

      <AppShell
        header={
          <div className="flex flex-wrap items-center justify-between w-full gap-2">
            <div className="flex items-center gap-3">
              <Link
                href="/"
                className="atlas-wordmark text-text-primary hover:text-accent transition-colors"
              >
                RepoAtlas
              </Link>
              <span className="rounded bg-surface-elevated px-2 py-0.5 text-xs font-mono text-accent border border-border-subtle">
                {graph ? `${graph.stats.totalFiles} nodes` : isLoading ? "Loading…" : "—"}
              </span>
            </div>

            <form
              className="flex min-w-0 flex-1 flex-wrap items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (!needsSignIn) startAnalysis(inputUrl);
              }}
            >
              <div className="min-w-40 flex-1">
                <Input
                  aria-label="Repository URL"
                  aria-invalid={Boolean(inputError)}
                  aria-describedby={inputError ? "workspace-url-error" : undefined}
                  value={inputUrl}
                  onChange={(event) => {
                    setInputUrl(event.target.value);
                    setInputError(null);
                  }}
                  placeholder="github.com/owner/repository"
                />
              </div>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={
                  (!gallery && !session.data) ||
                  needsSignIn ||
                  submit.isPending ||
                  (!gallery && session.isPending)
                }
                isLoading={submit.isPending}
              >
                Analyze
              </Button>
              {inputError && (
                <p id="workspace-url-error" role="alert" className="w-full text-xs text-danger">
                  {inputError}
                </p>
              )}
            </form>
            <Link href="/" className="text-sm text-text-secondary hover:text-accent">
              Gallery
            </Link>
          </div>
        }
        sidebar={
          graph ? (
            <div className="flex h-full min-h-0 w-full flex-col overflow-hidden">
              <SearchFilterBar graph={graph} onSelectNode={handleSelectNode} />
              {impactTargetId ? (
                <ImpactPanel
                  key={impactTargetId}
                  graph={graph}
                  targetNodeId={impactTargetId}
                  onSelectNode={handleSelectNode}
                  onClose={clearImpactMode}
                />
              ) : selectedNode ? (
                <DetailsPanel
                  key={selectedNode.id}
                  node={selectedNode}
                  fileDetail={detail.data}
                  detailError={detail.error?.message}
                  onRetryDetail={() => void detail.refetch()}
                  graph={graph}
                  onClose={clearSelection}
                  onSelectNode={handleSelectNode}
                  onAnalyzeImpact={(nodeId) => setImpactTarget(nodeId)}
                />
              ) : (
                <Panel className="min-h-0 flex-1 rounded-none border-none">
                  <PanelHeader
                    title="Graph Topology"
                    subtitle={`${graph.repo.owner}/${graph.repo.name} @ ${graph.repo.commitSha.slice(0, 7)}`}
                  />
                  <PanelContent className="space-y-2">
                    <div className="flex justify-between text-xs text-text-secondary">
                      <span>Total Files</span>
                      <span className="font-mono text-text-primary">{graph.stats.totalFiles}</span>
                    </div>
                    <div className="flex justify-between text-xs text-text-secondary">
                      <span>Dependency Edges</span>
                      <span className="font-mono text-text-primary">{graph.edges.length}</span>
                    </div>
                    <div className="flex justify-between text-xs text-text-secondary">
                      <span>Lines of Code</span>
                      <span className="font-mono text-text-primary">
                        {(graph.stats.totalLoc / 1000).toFixed(1)}k
                      </span>
                    </div>
                    <div className="flex justify-between text-xs text-text-secondary">
                      <span>Symbols</span>
                      <span className="font-mono text-text-primary">
                        {graph.stats.totalSymbols}
                      </span>
                    </div>
                    <div className="flex justify-between text-xs text-text-secondary">
                      <span>Physics Engine</span>
                      <span className="font-mono text-accent text-[11px]">
                        ForceAtlas2 (Worker)
                      </span>
                    </div>
                  </PanelContent>
                </Panel>
              )}
            </div>
          ) : null
        }
      >
        <div className="relative h-full w-full overflow-hidden bg-surface-base">
          {canvasContent}
        </div>
      </AppShell>
    </>
  );
}

function ExploreRoute() {
  const params = useSearchParams();
  const galleryId = params.get("gallery") ?? "";
  const analysisId = galleryId || params.get("analysis") || "";
  const repo = params.get("repo") ?? "";
  const repoUrl = /^[\w.-]+\/[\w.-]+$/.test(repo) ? `https://github.com/${repo}` : repo;
  return (
    <ExploreContent
      key={`${Boolean(galleryId)}:${analysisId}:${repoUrl}`}
      analysisId={analysisId}
      repoUrl={repoUrl}
      gallery={Boolean(galleryId)}
    />
  );
}

export default function ExplorePage() {
  return (
    <React.Suspense fallback={<div className="h-screen w-screen bg-surface-base" />}>
      <ExploreRoute />
    </React.Suspense>
  );
}
