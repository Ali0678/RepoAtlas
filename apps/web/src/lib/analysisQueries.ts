"use client";

import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import {
  ApiError,
  getAnalysis,
  getCurrentUser,
  getFileDetail,
  getGraph,
  getGallery,
  openAnalysisEvents,
  submitAnalysis,
} from "@/lib/api";

const analysisKey = (id: string) => ["analysis", id] as const;
const terminal = (status: string | undefined) => status === "complete" || status === "failed";

interface ProgressUpdate {
  analysis_id: string;
  status: string;
  stage: string;
  percent: number | null;
  message: string;
}

function readProgress(data: string): ProgressUpdate | null {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (!value || typeof value !== "object") return null;
  if (
    !("analysis_id" in value) ||
    typeof value.analysis_id !== "string" ||
    !("status" in value) ||
    typeof value.status !== "string" ||
    !("stage" in value) ||
    typeof value.stage !== "string" ||
    !("message" in value) ||
    typeof value.message !== "string" ||
    !("percent" in value) ||
    !(
      value.percent === null ||
      (typeof value.percent === "number" && value.percent >= 0 && value.percent <= 100)
    )
  )
    return null;
  return {
    analysis_id: value.analysis_id,
    status: value.status,
    stage: value.stage,
    percent: value.percent,
    message: value.message,
  };
}

export function useSession(enabled = true) {
  return useQuery({
    queryKey: ["session"],
    queryFn: ({ signal }) => getCurrentUser(signal),
    enabled,
    staleTime: 30_000,
  });
}

export function useSubmitAnalysis() {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: submitAnalysis,
    onSuccess: (analysis) => cache.setQueryData(analysisKey(analysis.analysis_id), analysis),
  });
}

export function useAnalysis(id: string, enabled: boolean) {
  const cache = useQueryClient();
  const status = useQuery({
    queryKey: analysisKey(id),
    queryFn: ({ signal }) => getAnalysis(id, signal),
    enabled: enabled && Boolean(id),
    refetchInterval: (query) =>
      terminal(query.state.data?.status) ||
      (query.state.error instanceof ApiError && query.state.error.status < 500)
        ? false
        : 5_000,
  });
  const streaming =
    enabled && Boolean(status.data) && !terminal(status.data?.status) && !status.isError;

  useEffect(() => {
    if (!streaming || typeof EventSource === "undefined") return;
    const source = openAnalysisEvents(id);
    source.addEventListener("progress", (event: MessageEvent<string>) => {
      const update = readProgress(event.data);
      if (!update || update.analysis_id !== id) return;
      cache.setQueryData(["progress", id], update);
      if (terminal(update.status)) {
        source.close();
        void cache.invalidateQueries({ queryKey: analysisKey(id), exact: true });
      }
    });
    return () => source.close();
  }, [cache, id, streaming]);

  const progress = useQuery<ProgressUpdate>({ queryKey: ["progress", id], queryFn: skipToken });
  return { status, progress: terminal(status.data?.status) ? undefined : progress.data };
}

export function useGallery() {
  return useQuery({
    queryKey: ["gallery"],
    queryFn: ({ signal }) => getGallery(signal),
    staleTime: 30_000,
    refetchInterval: (query) => (query.state.data?.length === 0 ? 30_000 : false),
  });
}

export function useGraph(id: string, enabled: boolean, gallery = false) {
  return useQuery({
    queryKey: ["graph", id, gallery],
    queryFn: ({ signal }) => getGraph(id, signal, gallery),
    enabled: enabled && Boolean(id),
    staleTime: 300_000,
  });
}

export function useFileDetail(id: string, fileId: string, enabled: boolean, gallery = false) {
  return useQuery({
    queryKey: ["file", id, fileId, gallery],
    queryFn: ({ signal }) => getFileDetail(id, fileId, signal, gallery),
    enabled: enabled && Boolean(id && fileId),
    staleTime: 300_000,
  });
}
