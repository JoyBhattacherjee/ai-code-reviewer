import { useState } from "react";
import { Check, Copy } from "lucide-react";

function Inline({ text }) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((p, i) => {
    if (p.startsWith("`") && p.endsWith("`") && p.length > 2) return <code key={i}>{p.slice(1, -1)}</code>;
    if (p.startsWith("**") && p.endsWith("**") && p.length > 4) return <strong key={i}>{p.slice(2, -2)}</strong>;
    return <span key={i}>{p}</span>;
  });
}

export function CodeBlock({ code, label }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {
      /* clipboard unavailable */
    }
  };
  return (
    <div className="codeblock">
      <div className="codeblock-bar">
        <span>{label || "code"}</span>
        <button onClick={copy} aria-label="Copy code">
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>{code.replace(/\n$/, "")}</pre>
    </div>
  );
}

/** Minimal markdown: ``` fences, `inline code`, **bold**, blank-line paragraphs. */
export default function RichText({ text }) {
  if (!text) return null;
  const segments = text.split(/```(?:[\w+-]+)?\n?([\s\S]*?)```/g);
  return (
    <div className="rich">
      {segments.map((seg, i) =>
        i % 2 === 1 ? (
          <CodeBlock key={i} code={seg} />
        ) : (
          seg
            .split(/\n{2,}/)
            .filter((p) => p.trim())
            .map((p, j) => (
              <p key={`${i}-${j}`}>
                <Inline text={p.trim()} />
              </p>
            ))
        )
      )}
    </div>
  );
}
