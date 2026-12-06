import { useState } from "react";
import { Database, GitBranch, Trash2 } from "lucide-react";
import { api } from "../api.js";
import { timeAgo, toast, useFetch } from "../lib.jsx";
import { Badge, Button, Card, EmptyState, ErrorBanner, PageHeader } from "../components/ui.jsx";

export default function Repos() {
  const [repo, setRepo] = useState("");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  // Poll quickly while anything is indexing, otherwise relax.
  const { data, reload, loading } = useFetch(() => api.listRepos(), [], { interval: 2500 });

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.indexRepo(repo.trim(), ref.trim());
      setRepo("");
      setRef("");
      toast("Indexing started — this can take a minute", "good");
      reload(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (name) => {
    try {
      await api.deleteRepo(name);
      toast(`Removed ${name}`);
      reload(true);
    } catch (err) {
      toast(err.message, "bad");
    }
  };

  const tone = { ready: "good", indexing: "info", failed: "bad" };

  return (
    <div className="stack-lg">
      <PageHeader title="Repositories" subtitle="Indexed repositories give the agent code to retrieve while it reviews." />

      <Card>
        <form className="inline-form" onSubmit={submit}>
          <label className="field grow">
            <span>GitHub repository</span>
            <input className="input mono" placeholder="owner/name" value={repo} onChange={(e) => setRepo(e.target.value)} pattern="[\w.\-]+/[\w.\-]+" required />
          </label>
          <label className="field">
            <span>Branch / tag <em>(optional)</em></span>
            <input className="input mono" placeholder="default branch" value={ref} onChange={(e) => setRef(e.target.value)} />
          </label>
          <Button type="submit" busy={busy} icon={Database}>Index repository</Button>
        </form>
        <p className="hint">Private repositories need a <code>GITHUB_TOKEN</code> with read access on the server.</p>
        {error && <ErrorBanner>{error}</ErrorBanner>}
      </Card>

      {data && data.length === 0 && !loading && (
        <Card>
          <EmptyState icon={Database} title="Nothing indexed yet">
            Index a repo above, then pick it when you start a review to get context-aware findings.
          </EmptyState>
        </Card>
      )}

      <div className="repo-grid">
        {(data || []).map((m) => (
          <Card key={m.repo} className="repo-card">
            <div className="row between">
              <div className="row gap">
                <GitBranch size={18} className="muted" />
                <strong className="mono">{m.repo}</strong>
              </div>
              <Badge tone={tone[m.status]} dot={m.status === "indexing"}>{m.status}</Badge>
            </div>
            {m.status === "failed" ? (
              <p className="error-text small">{m.error}</p>
            ) : (
              <dl className="meta-grid">
                <div><dt>Files</dt><dd>{m.files.toLocaleString()}</dd></div>
                <div><dt>Chunks</dt><dd>{m.chunks.toLocaleString()}</dd></div>
                <div><dt>Ref</dt><dd className="mono">{m.ref || "default"}</dd></div>
                <div><dt>Indexed</dt><dd>{m.indexed_at ? timeAgo(m.indexed_at) : "…"}</dd></div>
              </dl>
            )}
            <div className="row end">
              <Button variant="ghost" size="sm" icon={Trash2} onClick={() => remove(m.repo)}>Remove</Button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
