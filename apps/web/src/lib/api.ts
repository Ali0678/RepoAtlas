import type { components } from "@/types/api.generated";

const apiOrigin = (process.env.NEXT_PUBLIC_API_ORIGIN ?? "http://localhost:8000").replace(
  /\/$/,
  ""
);
export const signInUrl = `${apiOrigin}/api/v1/auth/github/login`;
export const oauthReturnKey = "repoatlas:oauth-return";

export type AnalysisStatus = components["schemas"]["AnalysisStatusResponse"];
export type FileDetail = components["schemas"]["FileDetail"];
export type GalleryEntry = components["schemas"]["GalleryEntry"];
export type CurrentUser = components["schemas"]["CurrentUser"];

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiOrigin}${path}`, { credentials: "include", ...options });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
    throw new ApiError(
      response.status,
      typeof detail === "string" ? detail : `The API returned HTTP ${response.status}.`
    );
  }
  return response.json() as Promise<T>;
}

function analysisPath(id: string) {
  return `/api/v1/analyses/${encodeURIComponent(id)}`;
}

export function getCurrentUser(signal: AbortSignal) {
  return request<CurrentUser>("/api/v1/me", { signal }).catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  });
}

export function submitAnalysis(repoUrl: string) {
  const body: components["schemas"]["CreateAnalysisRequest"] = { repo_url: repoUrl };
  return request<AnalysisStatus>("/api/v1/analyses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function getAnalysis(id: string, signal: AbortSignal) {
  return request<AnalysisStatus>(analysisPath(id), { signal });
}

export function getGallery(signal: AbortSignal) {
  return request<GalleryEntry[]>("/api/v1/gallery", { signal, credentials: "omit" });
}

export function getGraph(id: string, signal: AbortSignal, gallery = false) {
  const path = gallery ? `/api/v1/gallery/${encodeURIComponent(id)}` : analysisPath(id);
  return request<components["schemas"]["RepoGraph"]>(`${path}/graph`, {
    signal,
    credentials: gallery ? "omit" : "include",
  });
}

export function getFileDetail(id: string, fileId: string, signal: AbortSignal, gallery = false) {
  const path = gallery ? `/api/v1/gallery/${encodeURIComponent(id)}` : analysisPath(id);
  return request<FileDetail>(`${path}/files/${encodeURIComponent(fileId)}`, {
    signal,
    credentials: gallery ? "omit" : "include",
  });
}

export function openAnalysisEvents(id: string) {
  return new EventSource(`${apiOrigin}${analysisPath(id)}/events`, { withCredentials: true });
}
