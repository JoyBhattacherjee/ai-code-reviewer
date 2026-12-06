import { BookOpen, Bug, FlaskConical, Gauge, Palette, ShieldAlert, ThumbsDown, ThumbsUp, Wrench } from "lucide-react";
import { CodeBlock } from "./RichText.jsx";
import RichText from "./RichText.jsx";
import { SeverityBadge, cx } from "./ui.jsx";

const CATEGORY_ICONS = {
  bug: Bug,
  security: ShieldAlert,
  performance: Gauge,
  maintainability: Wrench,
  style: Palette,
  testing: FlaskConical,
  docs: BookOpen,
};

export default function FindingCard({ finding, index, onFeedback, inline = false, active = false }) {
  const Icon = CATEGORY_ICONS[finding.category] || Bug;
  const pct = Math.round(finding.confidence * 100);
  const vote = (v) => onFeedback(index, finding.feedback === v ? null : v);

  return (
    <article id={`finding-${index}`} className={cx("finding", inline && "finding-inline", active && "flash")} data-sev={finding.severity}>
      <header className="finding-head">
        <SeverityBadge severity={finding.severity} />
        <span className="chip">
          <Icon size={12} /> {finding.category}
        </span>
        <span className="chip mono" title="Model confidence">
          {pct}% sure
        </span>
        {!inline && (
          <span className="finding-loc mono">
            {finding.file.split("/").pop()}
            {finding.line ? `:${finding.line}` : ""}
          </span>
        )}
      </header>
      <h4>{finding.title}</h4>
      <RichText text={finding.body} />
      {finding.suggestion && <CodeBlock code={finding.suggestion} label="Suggested fix" />}
      {finding.citations?.length > 0 && (
        <div className="citations">
          <span>Based on</span>
          {finding.citations.map((c) => (
            <code key={c}>{c}</code>
          ))}
        </div>
      )}
      <footer className="finding-foot">
        <span className="muted small">Was this helpful?</span>
        <button className={cx("icon-btn", finding.feedback === "up" && "on-good")} onClick={() => vote("up")} aria-label="Helpful" aria-pressed={finding.feedback === "up"}>
          <ThumbsUp size={14} />
        </button>
        <button className={cx("icon-btn", finding.feedback === "down" && "on-bad")} onClick={() => vote("down")} aria-label="Not helpful" aria-pressed={finding.feedback === "down"}>
          <ThumbsDown size={14} />
        </button>
      </footer>
    </article>
  );
}
