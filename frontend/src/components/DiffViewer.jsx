import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, FileCode2, FilePlus2, FileX2, MoveRight } from "lucide-react";
import FindingCard from "./FindingCard.jsx";
import { Badge, cx } from "./ui.jsx";

const STATUS_ICON = { added: FilePlus2, deleted: FileX2, renamed: MoveRight, modified: FileCode2 };
const STATUS_TONE = { added: "good", deleted: "bad", renamed: "info", modified: "muted" };

function FileDiff({ file, findings, onFeedback, activeIndex }) {
  const totalLines = file.hunks.reduce((n, h) => n + h.lines.length, 0);
  const [open, setOpen] = useState(totalLines <= 400 || findings.length > 0);
  const Icon = STATUS_ICON[file.status] || FileCode2;

  const { fileLevel, byLine } = useMemo(() => {
    const byLine = new Map();
    const fileLevel = [];
    for (const f of findings) {
      if (f.line == null) fileLevel.push(f);
      else byLine.set(f.line, [...(byLine.get(f.line) || []), f]);
    }
    return { fileLevel, byLine };
  }, [findings]);

  return (
    <section className="diff-file" id={`file-${file.path}`}>
      <button className="diff-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        <Icon size={16} className="muted" />
        <span className="mono path">
          {file.status === "renamed" && file.old_path ? `${file.old_path} → ` : ""}
          {file.path}
        </span>
        <Badge tone={STATUS_TONE[file.status]}>{file.status}</Badge>
        {findings.length > 0 && <Badge tone="warn">{findings.length} finding{findings.length > 1 ? "s" : ""}</Badge>}
        <span className="grow" />
        <span className="stat-add mono">+{file.additions}</span>
        <span className="stat-del mono">−{file.deletions}</span>
      </button>

      {open && (
        <>
          {fileLevel.map((f) => (
            <div className="diff-note" key={f.__i}>
              <FindingCard finding={f} index={f.__i} onFeedback={onFeedback} inline active={activeIndex === f.__i} />
            </div>
          ))}
          {file.binary && <p className="muted pad">Binary file not shown.</p>}
          <div className="diff-scroll">
            <table className="diff-table">
              <tbody>
                {file.hunks.map((h, hi) => (
                  <HunkRows key={hi} hunk={h} byLine={byLine} onFeedback={onFeedback} activeIndex={activeIndex} />
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function HunkRows({ hunk, byLine, onFeedback, activeIndex }) {
  return (
    <>
      <tr className="hunk-row">
        <td colSpan={4} className="mono">
          {hunk.header}
        </td>
      </tr>
      {hunk.lines.map((ln, i) => {
        const attached = ln.type !== "del" && ln.new_no != null ? byLine.get(ln.new_no) : null;
        return (
          <FragmentRows key={i} ln={ln} attached={attached} onFeedback={onFeedback} activeIndex={activeIndex} />
        );
      })}
    </>
  );
}

function FragmentRows({ ln, attached, onFeedback, activeIndex }) {
  const sign = ln.type === "add" ? "+" : ln.type === "del" ? "−" : " ";
  return (
    <>
      <tr className={cx("diff-row", ln.type, attached && "has-finding")}>
        <td className="num">{ln.old_no ?? ""}</td>
        <td className="num">{ln.new_no ?? ""}</td>
        <td className="sign">{sign}</td>
        <td className="code">
          <pre>{ln.content || " "}</pre>
        </td>
      </tr>
      {attached && (
        <tr className="finding-row">
          <td colSpan={4}>
            {attached.map((f) => (
              <FindingCard key={f.__i} finding={f} index={f.__i} onFeedback={onFeedback} inline active={activeIndex === f.__i} />
            ))}
          </td>
        </tr>
      )}
    </>
  );
}

export default function DiffViewer({ files, findings, onFeedback, activeIndex }) {
  const byFile = useMemo(() => {
    const m = new Map();
    findings.forEach((f) => m.set(f.file, [...(m.get(f.file) || []), f]));
    return m;
  }, [findings]);

  return (
    <div className="diff">
      {files.map((f) => (
        <FileDiff key={f.path} file={f} findings={byFile.get(f.path) || []} onFeedback={onFeedback} activeIndex={activeIndex} />
      ))}
    </div>
  );
}
