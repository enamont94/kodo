import { Fragment, useState } from "react";
import { Check, Copy } from "lucide-react";

export function CopyButton({ value }: { value: string }) {
  const [done, set] = useState(false);
  return (
    <button
      type="button"
      className="copy"
      onClick={() =>
        navigator.clipboard
          .writeText(value)
          .then(() => {
            set(true);
            setTimeout(() => set(false), 1600);
          })
          .catch(() => {})
      }
    >
      {done ? <Check /> : <Copy />}
      <span aria-live="polite">{done ? "Copié" : "Copier"}</span>
    </button>
  );
}
function inline(line: string) {
  return line
    .split(/(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\(https:\/\/[^\s)]+\))/g)
    .map((part, i) => {
      if (part.length > 2 && part.startsWith("`") && part.endsWith("`"))
        return <code key={i}>{part.slice(1, -1)}</code>;
      if (part.length > 4 && part.startsWith("**") && part.endsWith("**"))
        return <strong key={i}>{part.slice(2, -2)}</strong>;
      const link = part.match(/^\[([^\]]+)\]\((https:\/\/[^\s)]+)\)$/);
      if (link)
        return (
          <a key={i} href={link[2]} target="_blank" rel="noreferrer noopener">
            {link[1]}
          </a>
        );
      return part;
    });
}
const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((c) => c.trim());
const separator = (line: string) =>
  /^\s*\|?[\s:|-]+\|?\s*$/.test(line) && line.includes("---");
type Bar = { label: string; value: number };
function bars(source: string): Bar[] | null {
  try {
    const data: unknown = JSON.parse(source);
    return Array.isArray(data) &&
      data.length > 0 &&
      data.length <= 20 &&
      data.every(
        (x) =>
          typeof x?.label === "string" &&
          Number.isFinite(x.value) &&
          x.value >= 0,
      )
      ? data
      : null;
  } catch {
    return null; // An invalid chart stays readable as code.
  }
}
function block(lang: string, code: string[], key: number) {
  const source = code.join("\n");
  if (lang === "flow" && code.length > 0 && code.length <= 20)
    return (
      <figure className="answerFlow" key={key} aria-label="Architecture">
        {code
          .filter((x) => x.trim())
          .map((step, n) => (
            <Fragment key={n}>
              {n > 0 && <span aria-hidden="true">↓</span>}
              <div>{inline(step.trim())}</div>
            </Fragment>
          ))}
      </figure>
    );
  const chart = lang === "chart" ? bars(source) : null;
  if (chart) {
    const max = Math.max(1, ...chart.map((x) => x.value));
    return (
      <figure className="answerChart" key={key} aria-label="Graphique à barres">
        {chart.map((x, n) => (
          <div key={n}>
            <span>{x.label}</span>
            <div className="chartTrack">
              <div style={{ width: (100 * x.value) / max + "%" }} />
            </div>
            <strong>{x.value}</strong>
          </div>
        ))}
      </figure>
    );
  }
  return (
    <div className="answerCode" key={key}>
      <div>
        <small>{lang || "Code"}</small>
        <CopyButton value={source} />
      </div>
      <pre tabIndex={0}>
        <code>{source}</code>
      </pre>
    </div>
  );
}
/** Render model text as React nodes, never as executable HTML. */
export function Answer({ value }: { value: string }) {
  const nodes: React.ReactNode[] = [];
  const lines = value.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i],
      key = i;
    if (!line.trim()) continue;
    const fence = line.match(/^\s*```(.*)/);
    if (fence) {
      const code: string[] = [];
      while (++i < lines.length && !/^\s*```/.test(lines[i]))
        code.push(lines[i]);
      nodes.push(block(fence[1].trim(), code, key));
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && separator(lines[i + 1])) {
      const headers = cells(line),
        rows: string[][] = [];
      i++;
      while (i + 1 < lines.length && lines[i + 1].trim().includes("|"))
        rows.push(cells(lines[++i]));
      nodes.push(
        <div className="answerTable" key={key} tabIndex={0}>
          <table>
            <thead>
              <tr>
                {headers.map((h, n) => (
                  <th key={n}>{inline(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, n) => (
                <tr key={n}>
                  {headers.map((_, c) => (
                    <td key={c}>{inline(row[c] || "")}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    const task = line.match(/^\s*[-*]\s+\[([ xX])\]\s+(.+)/);
    if (task) {
      const done = task[1] !== " ";
      nodes.push(
        <div className={"check" + (done ? " done" : "")} key={key}>
          <i aria-hidden="true">{done && <Check />}</i>
          <span>
            <span className="sr">{done ? "Fait : " : "À faire : "}</span>
            {inline(task[2])}
          </span>
        </div>,
      );
      continue;
    }
    const heading = line.match(/^#{1,6}\s+(.+)/);
    const item = line.match(/^(\s*)(?:[-*•]|(\d+)[.)])\s+(.+)/);
    if (heading) nodes.push(<h3 key={key}>{inline(heading[1])}</h3>);
    else if (/^\s*([-*_])\1{2,}\s*$/.test(line)) nodes.push(<hr key={key} />);
    else if (item)
      nodes.push(
        <div
          className="answerBullet"
          key={key}
          style={{ marginLeft: Math.min(item[1].length, 6) * 8 }}
        >
          <span>{item[2] ? item[2] + "." : "•"}</span>
          <div>{inline(item[3])}</div>
        </div>,
      );
    else nodes.push(<p key={key}>{inline(line.replace(/^>\s?/, ""))}</p>);
  }
  return <div className="answer">{nodes}</div>;
}
