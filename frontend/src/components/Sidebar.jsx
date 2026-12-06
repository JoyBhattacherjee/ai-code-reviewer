import { Database, GitPullRequest, History, Sparkles } from "lucide-react";
import { navigate, useFetch } from "../lib.jsx";
import { api } from "../api.js";
import { cx } from "./ui.jsx";

const NAV = [
  { to: "/", label: "New review", icon: Sparkles, match: (p) => p === "/" },
  { to: "/history", label: "History", icon: History, match: (p) => p.startsWith("/history") || p.startsWith("/review/") },
  { to: "/repos", label: "Repositories", icon: Database, match: (p) => p.startsWith("/repos") },
];

export default function Sidebar({ path }) {
  const { data: health, error } = useFetch(() => api.health(), [], { interval: 20000 });
  const online = !!health && !error;

  return (
    <aside className="sidebar">
      <a className="brand" href="#/" onClick={(e) => { e.preventDefault(); navigate("/"); }}>
        <span className="brand-mark">
          <GitPullRequest size={18} />
        </span>
        <span>
          <strong>Reviewer</strong>
          <small>AI code review · RAG</small>
        </span>
      </a>

      <nav className="nav">
        {NAV.map(({ to, label, icon: Icon, match }) => (
          <a key={to} href={`#${to}`} className={cx(match(path) && "active")}>
            <Icon size={17} />
            {label}
          </a>
        ))}
      </nav>

      <div className="sidebar-foot">
        <div className="status-row">
          <span className={cx("led", online ? "ok" : "off")} />
          <span>{online ? "API online" : "API offline"}</span>
        </div>
        <div className="status-row">
          <span className={cx("led", health?.anthropic_configured ? "ok" : "warn")} />
          <span>{health?.anthropic_configured ? "Claude connected" : "No Anthropic key"}</span>
        </div>
        {health && <code className="model-tag">{health.model}</code>}
      </div>
    </aside>
  );
}
