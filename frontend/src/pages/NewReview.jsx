import { useMemo, useState } from "react";
import { ArrowRight, ClipboardPaste, Database, FlaskConical, GitPullRequest, Sparkles } from "lucide-react";
import { api } from "../api.js";
import { navigate, toast, useFetch } from "../lib.jsx";
import { SAMPLE_DIFF } from "../sample.js";
import { Badge, Button, Card, ErrorBanner, Segmented, Toggle } from "../components/ui.jsx";

const PR_RE = /github\.com\/([\w.-]+\/[\w.-]+)\/pull\/\d+/;

export default function NewReview() {
  const [mode, setMode] = useState("diff");
  const [prUrl, setPrUrl] = useState("");
  const [diff, setDiff] = useState("");
  const [title, setTitle] = useState("");
  const [repo, setRepo] = useState("");
  const [useRag, setUseRag] = useState(true);
  const [post, setPost] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const { data: repos } = useFetch(() => api.listRepos(), []);
  const { data: stats } = useFetch(() => api.stats(), []);
  const { data: health } = useFetch(() => api.health(), []);

  const readyRepos = useMemo(() => (repos || []).filter((r) => r.status === "ready"), [repos]);
  const activeRepo = mode === "pr" ? prUrl.match(PR_RE)?.[1] : repo;
  const indexed = !!activeRepo && readyRepos.some((r) => r.repo === activeRepo);
  const canSubmit = mode === "pr" ? PR_RE.test(prUrl) : diff.trim().length > 0;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const payload =
        mode === "pr"
          ? { pr_url: prUrl.trim(), title: title || null, use_rag: useRag && indexed, post_to_github: post }
          : { diff, title: title || null, repo: repo || null, use_rag: useRag && indexed };
      const review = await api.createReview(payload);
      toast("Review started", "good");
      navigate(`/review/${review.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const helpful = stats && stats.helpful_votes + stats.unhelpful_votes > 0
    ? Math.round((stats.helpful_votes / (stats.helpful_votes + stats.unhelpful_votes)) * 100)
    : null;

  return (
    <div className="stack-lg">
      <section className="hero">
        <Badge tone="accent" icon={Sparkles}>Powered by Claude · hybrid RAG</Badge>
        <h1>
          Code review with <span className="grad">full repository context</span>
        </h1>
        <p>
          Paste a diff or point at a pull request. The agent retrieves related code from your indexed repo, checks its
          assumptions with tools, and only reports issues it can back up.
        </p>
      </section>

      {health && !health.anthropic_configured && (
        <ErrorBanner>
          The server has no <code>ANTHROPIC_API_KEY</code> configured — reviews can’t start until you set it in <code>.env</code>.
        </ErrorBanner>
      )}

      <Card className="composer">
        <form onSubmit={submit}>
          <div className="row between wrap gap">
            <Segmented
              value={mode}
              onChange={setMode}
              options={[
                { value: "diff", label: "Paste a diff", icon: ClipboardPaste },
                { value: "pr", label: "GitHub PR", icon: GitPullRequest },
              ]}
            />
            {mode === "diff" && (
              <Button type="button" variant="ghost" size="sm" icon={FlaskConical} onClick={() => { setDiff(SAMPLE_DIFF); setTitle("Add user login"); }}>
                Load sample diff
              </Button>
            )}
          </div>

          {mode === "pr" ? (
            <label className="field">
              <span>Pull request URL</span>
              <input className="input mono" placeholder="https://github.com/owner/repo/pull/123" value={prUrl} onChange={(e) => setPrUrl(e.target.value)} autoFocus />
            </label>
          ) : (
            <label className="field">
              <span>Unified diff</span>
              <textarea className="input textarea mono" rows={12} spellCheck={false} placeholder={"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1,3 +1,4 @@\n ..."} value={diff} onChange={(e) => setDiff(e.target.value)} />
            </label>
          )}

          <div className="grid-2">
            <label className="field">
              <span>Title <em>(optional)</em></span>
              <input className="input" placeholder="What does this change do?" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
            </label>
            {mode === "diff" && (
              <label className="field">
                <span>Indexed repository <em>(for context)</em></span>
                <select className="input" value={repo} onChange={(e) => setRepo(e.target.value)}>
                  <option value="">None — review the diff only</option>
                  {readyRepos.map((r) => (
                    <option key={r.repo} value={r.repo}>{r.repo}</option>
                  ))}
                </select>
              </label>
            )}
          </div>

          <div className="options">
            <Toggle
              checked={useRag && indexed}
              disabled={!indexed}
              onChange={setUseRag}
              label="Use repository context (RAG)"
              hint={indexed ? `Retrieving from ${activeRepo}` : activeRepo ? `${activeRepo} isn’t indexed yet` : "Select or detect an indexed repository"}
            />
            {mode === "pr" && (
              <Toggle checked={post} onChange={setPost} label="Post review to GitHub" hint="Needs a GITHUB_TOKEN with write access" />
            )}
          </div>
          {!indexed && activeRepo && (
            <p className="hint">
              <Database size={14} /> Index this repo on the <a href="#/repos">Repositories</a> page to enable context-aware review.
            </p>
          )}

          {error && <ErrorBanner>{error}</ErrorBanner>}

          <div className="row end">
            <Button type="submit" busy={busy} disabled={!canSubmit} icon={Sparkles}>
              Start review <ArrowRight size={16} />
            </Button>
          </div>
        </form>
      </Card>

      {stats && stats.total_reviews > 0 && (
        <div className="stat-grid">
          <Stat label="Reviews" value={stats.total_reviews} />
          <Stat label="Findings raised" value={stats.total_findings} />
          <Stat label="Marked helpful" value={helpful == null ? "—" : `${helpful}%`} hint={`${stats.helpful_votes + stats.unhelpful_votes} votes`} />
          <Stat label="Critical + high" value={(stats.findings_by_severity.critical || 0) + (stats.findings_by_severity.high || 0)} />
        </div>
      )}
    </div>
  );
}

export function Stat({ label, value, hint }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      {hint && <span className="muted small">{hint}</span>}
    </div>
  );
}
