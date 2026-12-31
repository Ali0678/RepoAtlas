"use client";

import * as React from "react";
import Sigma from "sigma";
import { drawDiscNodeHover } from "sigma/rendering";
import FA2Layout from "graphology-layout-forceatlas2/worker";
import { createGraphologyFromRepo, EDGE_COLOR, layoutSettings } from "../lib/graphologyAdapter";
import {
  FLOW_SPEED_PER_MS,
  interpolateColor,
  phaseOffsetFor,
  pulseIntensity,
} from "../lib/visualPolish";
import { DEPTH_COLORS } from "@/features/impact/lib/impactAnalysis";
import { resolveNodeColor } from "../lib/colorModes";
import { useGraphStore } from "@/store/useGraphStore";
import type { RepoGraph, GraphNode } from "@/types/graph";

export interface GraphCanvasProps {
  data: RepoGraph;
  className?: string;
  // Optional external ref written by this component on mount.
  // The explore page passes its globalSigmaRef so the keyboard shortcuts
  // hook can read the renderer without prop drilling.
  sigmaRef?: React.RefObject<Sigma | null>;
}

// Edge flow colors: pulse between a deep blue and a bright highlight.
const EDGE_FLOW_BASE = "#9f5139";
const EDGE_FLOW_PEAK = "#ffd5a0";
// Active node pulses toward a pale blue, keeping cluster color visible.
const NODE_GLOW_TARGET = "#fff1c9";

export function GraphCanvas({ data, className, sigmaRef: externalSigmaRef }: GraphCanvasProps) {
  const containerRef = React.useRef<HTMLDivElement>(null);
  const sigmaRef = React.useRef<Sigma | null>(null);
  const layoutRef = React.useRef<FA2Layout | null>(null);
  const [isLayoutRunning, setIsLayoutRunning] = React.useState(true);
  const [fps, setFps] = React.useState<number | null>(null);

  // Animation clock shared with the reducers. A ref, not state: the value
  // changes every frame and must never re-render React.
  const flowPhaseRef = React.useRef(0);

  const selectedNodeId = useGraphStore((s) => s.selectedNodeId);
  const hoveredNodeId = useGraphStore((s) => s.hoveredNodeId);
  const matchingNodeIds = useGraphStore((s) => s.matchingNodeIds);
  const impactTargetId = useGraphStore((s) => s.impactTargetId);
  const impactedNodes = useGraphStore((s) => s.impactedNodes);
  const colorMode = useGraphStore((s) => s.colorMode);

  const clusterColorMap = React.useMemo(
    () => new Map(data.clusters.map((c) => [c.id, c.color])),
    [data.clusters]
  );

  React.useEffect(() => {
    if (!containerRef.current || !data) return;

    // 1. Build the validated graphology graph
    const graph = createGraphologyFromRepo(data);

    // 2. Instantiate Sigma WebGL renderer.
    // labelRenderedSizeThreshold: sigma hides labels of nodes whose
    // on-screen size (node size / sqrt(camera ratio)) falls below this.
    // Zooming in lowers the ratio, grows on-screen sizes, and reveals
    // labels progressively without any custom camera listener.
    const renderer = new Sigma(graph, containerRef.current, {
      renderEdgeLabels: false,
      minCameraRatio: 0.05,
      maxCameraRatio: 15,
      defaultNodeColor: "#f07853",
      defaultEdgeColor: EDGE_COLOR,
      labelFont: "Manrope, sans-serif",
      labelColor: { color: "#ede8d8" },
      defaultDrawNodeHover: (context, node, settings) => {
        // Sigma draws highlighted labels on a white backing.
        drawDiscNodeHover(context, node, { ...settings, labelColor: { color: "#14201c" } });
      },
      labelSize: 11,
      labelWeight: "500",
      labelRenderedSizeThreshold: 10,
      enableEdgeEvents: false,
      allowInvalidContainer: true,
    });

    sigmaRef.current = renderer;
    // Also populate the external ref so the keyboard hook can read the camera
    if (externalSigmaRef) externalSigmaRef.current = renderer;

    // 3. Register Sigma visual reducers for filter, hover and selection highlighting
    renderer.setSetting("nodeReducer", (node, nodeData) => {
      const state = useGraphStore.getState();

      // Filter layer: a node that fails the active filter is dimmed and loses
      // its label, even if it is hovered or selected. matchingNodeIds === null
      // means "no filter active", so the check is skipped entirely.
      if (state.matchingNodeIds !== null && !state.matchingNodeIds.has(node)) {
        return {
          ...nodeData,
          color: "#24312b",
          label: "",
          zIndex: 0,
        };
      }

      // --- Impact Mode Layer ---
      if (state.impactTargetId) {
        if (node === state.impactTargetId) {
          const glow = pulseIntensity(flowPhaseRef.current);
          return {
            ...nodeData,
            highlighted: true,
            zIndex: 20,
            size: nodeData.size * (1.4 + 0.3 * glow),
            color: DEPTH_COLORS[0],
            forceLabel: true,
          };
        }

        const depth = state.impactedNodes.get(node);
        if (depth !== undefined && depth > 0) {
          const depthColor = DEPTH_COLORS[depth as keyof typeof DEPTH_COLORS] ?? "#eab308";
          return {
            ...nodeData,
            highlighted: false,
            zIndex: 15 - depth,
            size: nodeData.size * Math.max(1.0, 1.3 - depth * 0.1),
            color: depthColor,
            forceLabel: true,
          };
        }

        // Unaffected node in impact mode: dim out
        return {
          ...nodeData,
          color: "#24312b",
          label: "",
          zIndex: 0,
        };
      }

      // --- Resolve Base Color by Active Color Mode ---
      const rawNode = (nodeData as unknown as { raw?: GraphNode }).raw;
      const baseColor = rawNode
        ? resolveNodeColor(rawNode, state.colorMode, clusterColorMap)
        : nodeData.color;

      const activeNode = state.hoveredNodeId || state.selectedNodeId;
      const activeNeighbors = state.hoveredNodeId
        ? state.hoveredNeighbors
        : state.selectedNeighbors;

      if (!activeNode) {
        return {
          ...nodeData,
          color: baseColor,
        };
      }

      // Hover pulses at half strength so selection reads as stronger.
      const amplitude = state.hoveredNodeId ? 0.5 : 1;

      if (node === activeNode) {
        const glow = pulseIntensity(flowPhaseRef.current) * amplitude;
        return {
          ...nodeData,
          highlighted: true,
          zIndex: 10,
          size: nodeData.size * (1.3 + 0.3 * glow),
          color: interpolateColor(baseColor, NODE_GLOW_TARGET, 0.4 * glow),
          forceLabel: true,
        };
      }

      if (activeNeighbors.has(node)) {
        return {
          ...nodeData,
          color: baseColor,
          highlighted: false,
          zIndex: 5,
          forceLabel: true,
        };
      }

      // Dim non-neighbor nodes
      return {
        ...nodeData,
        color: "#24312b",
        label: "",
        zIndex: 1,
      };
    });

    renderer.setSetting("edgeReducer", (edge, edgeData) => {
      const state = useGraphStore.getState();
      const [source, target] = graph.extremities(edge);

      // Filter layer: an edge survives only when both of its endpoints survive.
      if (
        state.matchingNodeIds !== null &&
        (!state.matchingNodeIds.has(source) || !state.matchingNodeIds.has(target))
      ) {
        return { ...edgeData, hidden: true };
      }

      // --- Impact Mode Layer ---
      if (state.impactTargetId) {
        const targetDepth = target === state.impactTargetId ? 0 : state.impactedNodes.get(target);
        const sourceDepth = source === state.impactTargetId ? 0 : state.impactedNodes.get(source);

        const isImpactEdge =
          targetDepth !== undefined && sourceDepth !== undefined && sourceDepth === targetDepth + 1;

        if (isImpactEdge) {
          const flow = pulseIntensity(flowPhaseRef.current, phaseOffsetFor(edge));
          return {
            ...edgeData,
            color: interpolateColor("#ea580c", "#fed7aa", flow),
            size: Math.max(2, edgeData.size * 1.8 + 1.5 * flow),
            zIndex: 10,
          };
        }

        return { ...edgeData, hidden: true };
      }

      const activeNode = state.hoveredNodeId || state.selectedNodeId;

      if (!activeNode) return edgeData;

      const isConnected = source === activeNode || target === activeNode;

      if (isConnected) {
        // Per-edge phase offset makes each edge pulse on its own rhythm,
        // reading as energy moving through the neighborhood.
        const amplitude = state.hoveredNodeId ? 0.5 : 1;
        const flow = pulseIntensity(flowPhaseRef.current, phaseOffsetFor(edge)) * amplitude;
        return {
          ...edgeData,
          color: interpolateColor(EDGE_FLOW_BASE, EDGE_FLOW_PEAK, flow),
          size: Math.max(1.8, edgeData.size * 1.5 + 1.6 * flow),
          zIndex: 10,
        };
      }

      // Hide edges not connected to active node
      return {
        ...edgeData,
        hidden: true,
      };
    });

    // 4. Register pointer interaction events
    renderer.on("enterNode", ({ node }) => {
      const neighbors = graph.neighbors(node);
      useGraphStore.getState().setHoveredNodeId(node, neighbors);
      renderer.refresh();
    });

    renderer.on("leaveNode", () => {
      useGraphStore.getState().resetHover();
      renderer.refresh();
    });

    renderer.on("clickNode", ({ node }) => {
      const neighbors = graph.neighbors(node);
      useGraphStore.getState().setSelectedNodeId(node, neighbors);

      renderer.refresh();
    });

    renderer.on("clickStage", () => {
      useGraphStore.getState().clearSelection();
      renderer.refresh();
    });

    // 5. Initialize ForceAtlas2 Web Worker supervisor
    const layout = new FA2Layout(graph, {
      settings: layoutSettings(graph.order),
    });

    layoutRef.current = layout;
    layout.start();
    setIsLayoutRunning(true);

    const autoStopTimer = setTimeout(() => {
      if (layout.isRunning()) {
        layout.stop();
        setIsLayoutRunning(false);
      }
    }, 4000);

    // 6. Cleanup on unmount
    return () => {
      clearTimeout(autoStopTimer);
      layout.stop();
      layout.kill();
      layoutRef.current = null;
      renderer.kill();
      sigmaRef.current = null;
      if (externalSigmaRef) externalSigmaRef.current = null;
    };
    // externalSigmaRef is a RefObject — its identity is stable and adding it to
    // the dep array would have no behavioral effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, clusterColorMap]);

  // Fit the whole neighborhood, including dependents added by a depth change.
  React.useEffect(() => {
    const renderer = sigmaRef.current;
    const focus = impactTargetId ?? selectedNodeId;
    if (!renderer || !focus) return;
    const center = renderer.getNodeDisplayData(focus);
    const { width, height } = renderer.getDimensions();
    if (!center || !width || !height) return;

    const camera = renderer.getCamera();
    const origin = renderer.framedGraphToViewport(center);
    const related = impactTargetId ? impactedNodes.keys() : renderer.getGraph().neighbors(focus);
    let ratio = 0.22;
    for (const id of related) {
      const point = renderer.getNodeDisplayData(id);
      if (!point) continue;
      const { x, y } = renderer.framedGraphToViewport(point);
      // Reserve a margin around the outermost node for labels and highlighting.
      const distance = Math.max(Math.abs(x - origin.x) / width, Math.abs(y - origin.y) / height);
      ratio = Math.max(ratio, (camera.ratio * distance) / 0.41);
    }
    camera.animate({ x: center.x, y: center.y, ratio }, { duration: 450 });
    renderer.refresh();
  }, [selectedNodeId, impactTargetId, impactedNodes]);

  // Reducer settings only take effect on a refresh. Hover and click handlers
  // call refresh() themselves, but filter, impact, and color mode changes arrive from React UI,
  // so this effect repaints the canvas whenever filters, impact, or color mode state change.
  React.useEffect(() => {
    sigmaRef.current?.refresh();
  }, [matchingNodeIds, impactTargetId, impactedNodes, colorMode]);

  // Edge flow animation loop. Runs while something is hovered, selected, or in impact mode:
  // each frame advances the shared clock by the real elapsed time
  // (frame-rate independent) and refreshes so the reducers re-evaluate with
  // the new phase. Cleanup cancels the loop on unmount or state change, and
  // one final refresh when the loop stops repaints the static end state.
  React.useEffect(() => {
    const renderer = sigmaRef.current;
    if (!renderer) return;

    if (
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      (!hoveredNodeId && !selectedNodeId && !impactTargetId)
    ) {
      renderer.refresh();
      return;
    }

    let frameId = 0;
    let last = performance.now();

    const tick = (now: number) => {
      flowPhaseRef.current += (now - last) * FLOW_SPEED_PER_MS;
      last = now;
      renderer.refresh();
      frameId = requestAnimationFrame(tick);
    };

    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [hoveredNodeId, selectedNodeId, impactTargetId]);

  // Dev-only FPS meter: sigma emits beforeRender on every render pass.
  React.useEffect(() => {
    if (process.env.NODE_ENV === "production") return;
    const renderer = sigmaRef.current;
    if (!renderer) return;

    let frames = 0;
    let windowStart = performance.now();

    const handleBeforeRender = () => {
      frames += 1;
      const now = performance.now();
      const elapsed = now - windowStart;
      if (elapsed >= 500) {
        setFps(Math.round((frames * 1000) / elapsed));
        frames = 0;
        windowStart = now;
      }
    };

    renderer.on("beforeRender", handleBeforeRender);
    return () => {
      renderer.off("beforeRender", handleBeforeRender);
    };
  }, [data]);

  function handleZoomIn() {
    sigmaRef.current?.getCamera().animatedZoom({ duration: 250 });
  }

  function handleZoomOut() {
    sigmaRef.current?.getCamera().animatedUnzoom({ duration: 250 });
  }

  function handleResetCamera() {
    sigmaRef.current?.getCamera().animatedReset({ duration: 250 });
  }

  function toggleLayout() {
    const layout = layoutRef.current;
    if (!layout) return;

    if (layout.isRunning()) {
      layout.stop();
      setIsLayoutRunning(false);
    } else {
      layout.start();
      setIsLayoutRunning(true);
    }
  }

  return (
    <div className={`atlas-terrain relative w-full h-full overflow-hidden ${className ?? ""}`}>
      {/* WebGL Canvas Target */}
      <div ref={containerRef} className="w-full h-full" />

      {/* Dev-only FPS meter */}
      {fps !== null ? (
        <div className="pointer-events-none absolute bottom-5 left-5 z-20 rounded border border-border-subtle bg-surface-panel/90 px-2 py-1 font-mono text-[11px] text-text-muted">
          {fps} fps
        </div>
      ) : null}

      {/* Floating Layout & Camera Controls */}
      <div className="absolute bottom-5 right-5 z-20 flex flex-col gap-1.5 rounded-lg border border-border-subtle bg-surface-panel/90 p-1.5 shadow-xl backdrop-blur select-none">
        <button
          type="button"
          onClick={toggleLayout}
          title={isLayoutRunning ? "Pause layout physics" : "Resume layout physics"}
          className="flex h-8 w-8 items-center justify-center rounded text-text-secondary hover:bg-surface-hover hover:text-text-primary transition-colors cursor-pointer relative"
        >
          {isLayoutRunning ? (
            <>
              <svg className="w-4 h-4 text-accent" fill="currentColor" viewBox="0 0 24 24">
                <path
                  fillRule="evenodd"
                  d="M6.75 5.25a.75.75 0 01.75.75v12a.75.75 0 01-1.5 0v-12a.75.75 0 01.75-.75zm10.5 0a.75.75 0 01.75.75v12a.75.75 0 01-1.5 0v-12a.75.75 0 01.75-.75z"
                  clipRule="evenodd"
                />
              </svg>
              <span className="absolute top-1 right-1 h-1.5 w-1.5 rounded-full bg-accent animate-ping" />
            </>
          ) : (
            <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 24 24">
              <path
                fillRule="evenodd"
                d="M4.5 5.653c0-1.426 1.529-2.33 2.779-1.643l11.54 6.348c1.295.712 1.295 2.573 0 3.285L7.28 19.991c-1.25.687-2.779-.217-2.779-1.643V5.653z"
                clipRule="evenodd"
              />
            </svg>
          )}
        </button>

        <div className="h-px bg-border-subtle/80 my-0.5" />

        <button
          type="button"
          onClick={handleZoomIn}
          title="Zoom in"
          className="flex h-8 w-8 items-center justify-center rounded text-text-secondary hover:bg-surface-hover hover:text-text-primary transition-colors cursor-pointer"
        >
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
        </button>

        <button
          type="button"
          onClick={handleZoomOut}
          title="Zoom out"
          className="flex h-8 w-8 items-center justify-center rounded text-text-secondary hover:bg-surface-hover hover:text-text-primary transition-colors cursor-pointer"
        >
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M20 12H4" />
          </svg>
        </button>

        <button
          type="button"
          onClick={handleResetCamera}
          title="Reset camera view"
          className="flex h-8 w-8 items-center justify-center rounded text-text-secondary hover:bg-surface-hover hover:text-text-primary transition-colors cursor-pointer"
        >
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4"
            />
          </svg>
        </button>
      </div>
    </div>
  );
}
