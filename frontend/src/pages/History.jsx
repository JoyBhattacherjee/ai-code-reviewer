import { FileText, GitPullRequest, Plus, Trash2 } from "lucide-react";
import { api } from "../api.js";
import { STATUSES, SEVERITIES, VERDICTS, navigate, timeAgo, toast, useFetch } from "../lib.jsx";
import { Badge, Button, Card, EmptyState, ErrorBanner, PageHeader, Spinner } from "../components/ui.jsx";

export default function History() {
  const { data, error, loading, reload } = useFetch(() => api.listReviews(), [], { interval: 4000 });

  const remove = async (e, id) => {
    e.stopPropagation();
    try {
      await api.deleteReview(id);
      toast("Review deleted");
      reload(true);
    } catch (err) {
      toast(err.message, "bad");
    }
  };

  return (
    <div className="stack-lg">
      <PageHeader
        title="Review history"
        subtitle="Every review is stored with its findings, diff and agent trace."
        actions={<Button icon={Plus} onClick={() => navigate("/")}>New review</Button>}
      />
      {error && <ErrorBanner>{error}</ErrorBanner>}
      {loading && !data && <div className="center pad"><Spinner size={22} /></div>}
      {data && data.length === 0 && (
        <Card>
          <EmptyState icon={FileText} title="No reviews yet" action={<Button onClick={() => navigate("/")}>Run your first review</Button>}>
            Paste a diff or a PR link and Claude will review it.
          </EmptyState>
        </Card>
      )}
      {data && data.length > 0 && (
        <div className="list">
          {data.map((r) => {
            const st = STATUSES[r.status];
            const verdict = r.verdict && VERDICTS[r.verdict];
            return (
              <article key={r.id} className="list-item" tabIndex={0} role="link" onClick={() => navigate(`/review/${r.id}`)} onKeyDown={(e) => e.key === "Enter" && navigate(`/review/${r.id}`)}>
                <div className="li-icon">{r.source === "github_pr" ? <GitPullRequest size={18} /> : <FileText size={18} />}</div>
                <div className="li-main">
                  <strong>{r.title}</strong>
                  <span className="muted small">
                    {r.repo || "diff only"} · {r.files_changed} file{r.files_changed === 1 ? "" : "s"} · {timeAgo(r.created_at)}
                    {r.rag_enabled && " · RAG"}
                  </span>
                </div>
                <div className="li-badges">
                  {SEVERITIES.filter((s) => r.finding_counts[s] > 0).map((s) => (
                    <span key={s} className="badge sev" data-sev={s}>
                      <span className="dot" />
                      {r.finding_counts[s]} {s}
                    </span>
                  ))}
                  {verdict && <Badge tone={verdict.tone}>{verdict.label}</Badge>}
                  <Badge tone={st.tone} dot={r.status === "running"}>{st.label}</Badge>
                </div>
                <button className="icon-btn" aria-label="Delete review" onClick={(e) => remove(e, r.id)}>
                  <Trash2 size={15} />
                </button>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
