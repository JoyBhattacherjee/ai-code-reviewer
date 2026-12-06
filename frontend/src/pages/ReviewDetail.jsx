import { useMemo, useState } from "react";
import { ArrowLeft, Clock, Coins, Database, ExternalLink, FileCode2, Trash2 } from "lucide-react";
import { api } from "../api.js";
import { SEVERITIES, STATUSES, VERDICTS, duration, navigate, timeAgo, toast, useReview } from "../lib.jsx";
import { Badge, Button, Card, EmptyState, ErrorBanner, Segmented, SeverityBadge, Spinner, cx } from "../components/ui.jsx";
import AgentTimeline from "../components/AgentTimeline.jsx";
import DiffViewer from "../components/DiffViewer.jsx";
import FindingCard from "../components/FindingCard.jsx";
import { Stat } from "./NewReview.jsx";

export default function ReviewDetail({ id }) {
  const { review, setReview, error } = useReview(id);
  const [tab, setTab] = useState("review");
  const [filter, setFilter] = useState("all");
  const [active, setActive] = useState(null);

  const findings = useMemo(() => (review?.findings || []).map((f, i) => ({ ...f, __i: i })), [review]);
  const visible = filter === "all" ? findings : findings.filter((f) => f.severity === filter);

  if (error) {
    return (
      <div className="stack-lg">
        <BackLink />
        <ErrorBanner>{error}</ErrorBanner>
      </div>
    );
  }
  if (!review) return <div className="center pad"><Spinner size={24} /></div>;

  const inProgress = review.status === "queued" || review.status === "running";
  const st = STATUSES[review.status];
  const verdict = review.verdict && VERDICTS[review.verdict];
  const added = review.files.reduce((n, f) => n + f.additions, 0);
  const removed = review.files.reduce((n, f) => n + f.deletions, 0);
  const counts = review.findings.reduce((m, f) => ({ ...m, [f.severity]: (m[f.severity] || 0) + 1 }), {});

  const onFeedback = async (index, vote) => {
    const prev = review;
    setReview({ ...review, findings: review.findings.map((f, i) => (i === index ? { ...f, feedback: vote } : f)) });
    try {
      setReview(await api.setFeedback(review.id, index, vote));
    } catch (e) {
      setReview(prev);
      toast(e.message, "bad");
    }
  };

  const jump = (f) => {
    setActive(f.__i);
    document.getElementById(`finding-${f.__i}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(() => setActive(null), 1800);
  };

  const remove = async () => {
    try {
      await api.deleteReview(review.id);
      toast("Review deleted");
      navigate("/history");
    } catch (e) {
      toast(e.message, "bad");
    }
  };

  return (
    <div className="stack-lg">
      <BackLink />

      <header className="review-head">
        <div className="grow">
          <div className="row gap wrap">
            <h1>{review.title}</h1>
            <Badge tone={st.tone} dot={inProgress}>{st.label}</Badge>
          </div>
          <p className="muted row gap wrap small meta-line">
            {review.pr_url ? (
              <a href={review.pr_url} target="_blank" rel="noreferrer"><ExternalLink size={13} /> {review.pr_url.replace("https://github.com/", "")}</a>
            ) : (
              <span><FileCode2 size={13} /> Pasted diff</span>
            )}
            {review.repo && <span><Database size={13} /> {review.repo}{review.rag_enabled ? " · RAG on" : ""}</span>}
            <span><Clock size={13} /> {timeAgo(review.created_at)}{duration(review.created_at, review.finished_at) ? ` · took ${duration(review.created_at, review.finished_at)}` : ""}</span>
            {(review.usage.input_tokens > 0) && (
              <span><Coins size={13} /> {(review.usage.input_tokens + review.usage.output_tokens).toLocaleString()} tokens</span>
            )}
          </p>
        </div>
        <Button variant="ghost" size="sm" icon={Trash2} onClick={remove}>Delete</Button>
      </header>

      {inProgress && (
        <Card className="working">
          <div className="row gap"><Spinner size={18} /><strong>Claude is reviewing this change…</strong></div>
          <p className="muted small">Live agent activity — this page updates automatically.</p>
          <AgentTimeline events={review.events} live />
        </Card>
      )}

      {review.status === "failed" && (
        <>
          <ErrorBanner><strong>Review failed.</strong> {review.error}</ErrorBanner>
          {review.events.length > 0 && <Card><AgentTimeline events={review.events} /></Card>}
        </>
      )}

      {review.status === "completed" && (
        <>
          <Card className="summary">
            <div className="row between wrap gap">
              <div className="row gap">
                {verdict && <Badge tone={verdict.tone}>{verdict.label}</Badge>}
                {review.posted_to_github && <Badge tone="info">Posted to GitHub</Badge>}
              </div>
              <div className="row gap wrap">
                {SEVERITIES.filter((s) => counts[s]).map((s) => (
                  <span key={s} className="badge sev" data-sev={s}><span className="dot" />{counts[s]} {s}</span>
                ))}
                {findings.length === 0 && <Badge tone="good">No issues found</Badge>}
              </div>
            </div>
            <p className="summary-text">{review.summary}</p>
            <div className="stat-grid compact">
              <Stat label="Files changed" value={review.files.length} />
              <Stat label="Lines" value={<><span className="stat-add">+{added}</span> <span className="stat-del">−{removed}</span></>} />
              <Stat label="Findings" value={findings.length} />
              <Stat label="Context chunks" value={review.rag_chunks_used} hint={review.rag_enabled ? "retrieved via RAG" : "RAG off"} />
            </div>
          </Card>

          <Segmented
            value={tab}
            onChange={setTab}
            options={[
              { value: "review", label: `Findings & diff` },
              { value: "activity", label: `Agent activity (${review.events.length})` },
            ]}
          />

          {tab === "activity" ? (
            <Card><AgentTimeline events={review.events} /></Card>
          ) : (
            <div className="detail-grid">
              <div className="stack">
                <DiffViewer files={review.files} findings={findings} onFeedback={onFeedback} activeIndex={active} />
              </div>

              <aside className="findings-panel">
                <div className="panel-head">
                  <strong>Findings</strong>
                  <span className="muted small">{visible.length} shown</span>
                </div>
                <div className="chips">
                  <button className={cx("chip-btn", filter === "all" && "on")} onClick={() => setFilter("all")}>All {findings.length}</button>
                  {SEVERITIES.filter((s) => counts[s]).map((s) => (
                    <button key={s} className={cx("chip-btn", filter === s && "on")} data-sev={s} onClick={() => setFilter(s)}>
                      {s} {counts[s]}
                    </button>
                  ))}
                </div>
                {findings.length === 0 ? (
                  <EmptyState title="Clean change">Nothing worth flagging in this diff.</EmptyState>
                ) : (
                  <ul className="finding-list">
                    {visible.map((f) => (
                      <li key={f.__i}>
                        <button onClick={() => jump(f)} data-sev={f.severity}>
                          <SeverityBadge severity={f.severity} />
                          <span className="fl-title">{f.title}</span>
                          <span className="fl-loc mono">{f.file}{f.line ? `:${f.line}` : ""}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </aside>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function BackLink() {
  return (
    <a className="back" href="#/history">
      <ArrowLeft size={15} /> All reviews
    </a>
  );
}
