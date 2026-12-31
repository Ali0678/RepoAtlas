"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { SurveyMap } from "@/components/SurveyMap";
import { oauthReturnKey } from "@/lib/api";
import { validateGitHubUrl } from "@/lib/validation";
import { useGallery } from "@/lib/analysisQueries";
export default function LandingPage() {
  const router = useRouter();
  const gallery = useGallery();
  const [url, setUrl] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  React.useEffect(() => {
    try {
      const destination = sessionStorage.getItem(oauthReturnKey);
      if (destination === null) return;
      sessionStorage.removeItem(oauthReturnKey);
      const search = new URLSearchParams(destination).toString();
      router.replace(search ? `/explore?${search}` : "/explore");
    } catch {
      // The landing page remains usable when browser storage is unavailable.
    }
  }, [router]);
  function analyze(event: React.FormEvent) {
    event.preventDefault();
    const result = validateGitHubUrl(url);
    if (!result.isValid || !result.data) {
      setError(result.error ?? "Enter a repository URL.");
      return;
    }
    setError(null);
    router.push(`/explore?${new URLSearchParams({ repo: result.data.cleanUrl })}`);
  }
  return (
    <div className="atlas-landing">
      <header className="atlas-nav">
        <Link href="/" className="atlas-wordmark" aria-label="RepoAtlas home">
          Repo<b>Atlas</b>.
        </Link>
        <nav aria-label="Main navigation">
          <a href="#field-notes">The collection</a>
          <Link href="https://github.com/Ali0678/RepoAtlas">GitHub ↗</Link>
          <Link href="/explore" className="text-accent">
            Open atlas ↗
          </Link>
        </nav>
      </header>
      <main>
        <section className="atlas-hero" aria-labelledby="hero-title">
          <div className="atlas-intro atlas-reveal">
            <div className="atlas-kicker">
              <span className="text-accent">✳</span> A field guide to unfamiliar code
            </div>
            <h1 id="hero-title">
              Every codebase
              <br />
              has a <em>landscape.</em>
            </h1>
            <p>
              Find the paths through it. Map the dependencies, follow the evidence, and see how one
              change travels through a repository.
            </p>
            <form onSubmit={analyze} className="atlas-form">
              <label htmlFor="repository-url" className="atlas-kicker">
                01 / Choose your territory
              </label>
              <div className="atlas-input-row">
                <input
                  id="repository-url"
                  aria-invalid={!!error}
                  aria-describedby={error ? "url-error" : undefined}
                  value={url}
                  onChange={(event) => {
                    setUrl(event.target.value);
                    setError(null);
                  }}
                  placeholder="github.com/owner/repository"
                />
                <button type="submit">Map repository ↗</button>
              </div>
              {error && (
                <p id="url-error" role="alert" className="text-danger text-xs mt-2">
                  {error}
                </p>
              )}
            </form>
          </div>
          <SurveyMap />
        </section>
        <section className="atlas-method atlas-reveal" aria-label="How to explore">
          {[
            [
              "01",
              "Read the terrain",
              "Files become landmarks. Imports draw the paths. Explore a repository at the scale that makes sense.",
            ],
            [
              "02",
              "Follow the evidence",
              "Search files and symbols, then open a file to see its dependencies.",
            ],
            [
              "03",
              "Trace the consequences",
              "Choose a file. Follow its dependents outward and see the reach of a potential change.",
            ],
          ].map(([number, title, copy]) => (
            <article key={number}>
              <span>{number} /</span>
              <h3>{title}</h3>
              <p>{copy}</p>
            </article>
          ))}
        </section>
        <section id="field-notes" className="atlas-library">
          <div className="atlas-section-title">
            <div>
              <div className="atlas-kicker">The collection</div>
              <h2>Start somewhere interesting.</h2>
            </div>
            <p>Explore a prepared dependency map without signing in.</p>
          </div>
          {gallery.isPending && <p role="status">Loading repository maps…</p>}
          {gallery.isError && (
            <div role="alert">
              <p>The collection is temporarily unavailable.</p>
              <button
                type="button"
                className="text-accent underline"
                onClick={() => void gallery.refetch()}
              >
                Retry
              </button>
            </div>
          )}
          {gallery.data?.length === 0 && (
            <p role="status">The collection is being prepared. Check back shortly.</p>
          )}
          <div className="atlas-repositories">
            {gallery.data?.map(({ analysisId, owner, name, language, description, commitSha }) => (
              <Link
                key={analysisId}
                href={`/explore?gallery=${analysisId}&repo=${encodeURIComponent(`${owner}/${name}`)}`}
                className="atlas-repo"
              >
                <div className="atlas-repo-top">
                  <span className="atlas-kicker">
                    {language} · {commitSha.slice(0, 7)}
                  </span>
                  <span className="atlas-arrow" aria-hidden="true">
                    ↗
                  </span>
                </div>
                <h3>
                  <span>{owner}/</span>
                  {name}
                </h3>
                <p>{description}</p>
              </Link>
            ))}
          </div>
        </section>
      </main>
      <footer className="atlas-footer">
        <span className="atlas-kicker">RepoAtlas / Built for finding your bearings</span>
        <span className="atlas-kicker">Public code. New perspectives. / 2026</span>
      </footer>
    </div>
  );
}
