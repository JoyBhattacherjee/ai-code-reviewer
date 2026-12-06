import { AlertTriangle, Brain, CornerDownRight, Info, Wrench, XCircle } from "lucide-react";
import { Spinner, cx } from "./ui.jsx";

const KIND = {
  info: { icon: Info, tone: "info" },
  thinking: { icon: Brain, tone: "accent" },
  tool_call: { icon: Wrench, tone: "accent" },
  tool_result: { icon: CornerDownRight, tone: "muted" },
  warning: { icon: AlertTriangle, tone: "warn" },
  error: { icon: XCircle, tone: "bad" },
};

const time = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export default function AgentTimeline({ events, live }) {
  return (
    <ol className="timeline">
      {events.map((e, i) => {
        const { icon: Icon, tone } = KIND[e.kind] || KIND.info;
        return (
          <li key={i} className={cx("tl-item", `tk-${tone}`)}>
            <span className="tl-dot">
              <Icon size={13} />
            </span>
            <div className="tl-body">
              <div className="tl-title">
                <strong className={cx(e.kind === "tool_call" && "mono")}>{e.title}</strong>
                <time className="muted small mono">{time(e.ts)}</time>
              </div>
              {e.detail && <pre className={cx("tl-detail", e.kind === "thinking" && "prose")}>{e.detail}</pre>}
            </div>
          </li>
        );
      })}
      {live && (
        <li className="tl-item tk-accent">
          <span className="tl-dot pulse">
            <Spinner size={13} />
          </span>
          <div className="tl-body">
            <div className="tl-title">
              <strong>Working…</strong>
            </div>
          </div>
        </li>
      )}
    </ol>
  );
}
