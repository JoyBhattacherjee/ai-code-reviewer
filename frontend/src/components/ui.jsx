import { Loader2 } from "lucide-react";

export const cx = (...c) => c.filter(Boolean).join(" ");

export function Spinner({ size = 16 }) {
  return <Loader2 size={size} className="spin" aria-label="Loading" />;
}

export function Button({ variant = "primary", size = "md", icon: Icon, busy, children, className, ...rest }) {
  return (
    <button className={cx("btn", `btn-${variant}`, size === "sm" && "btn-sm", className)} disabled={busy || rest.disabled} {...rest}>
      {busy ? <Spinner size={15} /> : Icon ? <Icon size={size === "sm" ? 14 : 16} /> : null}
      {children}
    </button>
  );
}

export function Badge({ tone = "muted", children, icon: Icon, dot }) {
  return (
    <span className={cx("badge", `tone-${tone}`)}>
      {dot && <span className="dot" />}
      {Icon && <Icon size={12} />}
      {children}
    </span>
  );
}

export function SeverityBadge({ severity }) {
  return (
    <span className="badge sev" data-sev={severity}>
      <span className="dot" />
      {severity}
    </span>
  );
}

export function Card({ className, children, ...rest }) {
  return (
    <section className={cx("card", className)} {...rest}>
      {children}
    </section>
  );
}

export function Toggle({ checked, onChange, disabled, label, hint }) {
  return (
    <label className={cx("toggle", disabled && "is-disabled")}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="track">
        <span className="thumb" />
      </span>
      <span className="toggle-text">
        <strong>{label}</strong>
        {hint && <small>{hint}</small>}
      </span>
    </label>
  );
}

export function Segmented({ value, onChange, options }) {
  return (
    <div className="seg" role="tablist">
      {options.map(({ value: v, label, icon: Icon }) => (
        <button key={v} role="tab" aria-selected={value === v} className={cx(value === v && "on")} onClick={() => onChange(v)}>
          {Icon && <Icon size={15} />}
          {label}
        </button>
      ))}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, children, action }) {
  return (
    <div className="empty">
      {Icon && (
        <div className="empty-icon">
          <Icon size={22} />
        </div>
      )}
      <h3>{title}</h3>
      <p>{children}</p>
      {action}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
      </div>
      {actions && <div className="row gap">{actions}</div>}
    </header>
  );
}

export function ErrorBanner({ children }) {
  return <div className="banner banner-bad">{children}</div>;
}
