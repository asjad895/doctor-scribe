import React from "react";

function isSafeUrl(url) {
  const s = String(url || "").trim();
  return /^https?:\/\//i.test(s) || /^data:image\//i.test(s) || /^data:audio\//i.test(s) || s.startsWith("/");
}

function renderInline(text, keyPrefix = "inl") {
  const tokens = [];
  // Matches: ![alt](url), [label](url), `code`, **bold**, *italic*
  const re = /(!\[[^\]]*\]\([^)]+\)|\[[^\]]+\]\([^)]+\)|`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let last = 0;
  let match;
  let idx = 0;
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) {
      tokens.push(text.slice(last, match.index));
    }
    const tok = match[0];
    if (tok.startsWith("![")) {
      const m = tok.match(/^!\[([^\]]*)\]\(([^)]+)\)$/);
      if (m && isSafeUrl(m[2])) {
        tokens.push(
          <img key={`${keyPrefix}-${idx++}`} src={m[2]} alt={m[1]} className="rich-inline-img" />
        );
      } else {
        tokens.push(tok);
      }
    } else if (tok.startsWith("[")) {
      const m = tok.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (m && isSafeUrl(m[2])) {
        tokens.push(
          <a key={`${keyPrefix}-${idx++}`} href={m[2]} target="_blank" rel="noopener noreferrer">
            {m[1]}
          </a>
        );
      } else {
        tokens.push(tok);
      }
    } else if (tok.startsWith("`")) {
      tokens.push(<code key={`${keyPrefix}-${idx++}`} className="rich-code">{tok.slice(1, -1)}</code>);
    } else if (tok.startsWith("**")) {
      tokens.push(<strong key={`${keyPrefix}-${idx++}`}>{tok.slice(2, -2)}</strong>);
    } else if (tok.startsWith("*")) {
      tokens.push(<em key={`${keyPrefix}-${idx++}`}>{tok.slice(1, -1)}</em>);
    }
    last = re.lastIndex;
  }
  if (last < text.length) tokens.push(text.slice(last));
  return tokens;
}

function MarkdownBlock({ content }) {
  const lines = String(content || "").replace(/\r\n/g, "\n").split("\n");
  const elements = [];
  let i = 0;
  let k = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Fenced code / mermaid graph block
    if (line.trim().startsWith("```")) {
      const lang = line.trim().slice(3).trim();
      const buf = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        buf.push(lines[i]);
        i++;
      }
      i++;
      elements.push(
        <div key={k++} className="rich-code-wrap">
          {lang && <div className="rich-code-lang">{lang}</div>}
          <pre className="rich-pre"><code>{buf.join("\n")}</code></pre>
        </div>
      );
      continue;
    }

    // Markdown table
    if (line.includes("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])) {
      const parseRow = (r) => r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const headers = parseRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|")) {
        rows.push(parseRow(lines[i]));
        i++;
      }
      elements.push(
        <div key={k++} style={{ overflowX: "auto", margin: "8px 0" }}>
          <table className="rx-table">
            <thead>
              <tr>{headers.map((h, hi) => <th key={hi}>{renderInline(h)}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, ri) => (
                <tr key={ri}>{r.map((c, ci) => <td key={ci}>{renderInline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Headings
    const hMatch = line.match(/^(#{1,3})\s+(.+)$/);
    if (hMatch) {
      const level = hMatch[1].length;
      const Tag = level === 1 ? "h3" : level === 2 ? "h4" : "h5";
      elements.push(<Tag key={k++} className="rich-heading">{renderInline(hMatch[2])}</Tag>);
      i++;
      continue;
    }

    // Bullet list (* or -)
    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
        i++;
      }
      elements.push(
        <ul key={k++} className="rich-list">
          {items.map((it, idx) => <li key={idx}>{renderInline(it, `ul-${k}-${idx}`)}</li>)}
        </ul>
      );
      continue;
    }

    // Ordered list (1. )
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
        i++;
      }
      elements.push(
        <ol key={k++} className="rich-list">
          {items.map((it, idx) => <li key={idx}>{renderInline(it, `ol-${k}-${idx}`)}</li>)}
        </ol>
      );
      continue;
    }

    if (!line.trim()) {
      i++;
      continue;
    }

    elements.push(<p key={k++} className="rich-p">{renderInline(line, `p-${k}`)}</p>);
    i++;
  }

  return <div className="rich-md">{elements}</div>;
}

export default function RichAgentContent({ text, blocks }) {
  const list = Array.isArray(blocks) && blocks.length > 0 ? blocks : [{ type: "markdown", content: text || "" }];
  return (
    <div className="rich-agent-wrap">
      {list.map((b, idx) => {
        const kind = String(b.type || "markdown").toLowerCase();
        if (kind === "reasoning") {
          return (
            <details key={idx} className="rich-reasoning">
              <summary>{b.title || "Reasoning & Sources"}</summary>
              <MarkdownBlock content={b.reasoning || b.content || ""} />
            </details>
          );
        }
        if (kind === "image" && isSafeUrl(b.url)) {
          return (
            <figure key={idx} className="rich-media-card">
              <img src={b.url} alt={b.caption || b.alt || "Agent image"} className="rich-media-img" />
              {b.caption && <figcaption className="muted">{b.caption}</figcaption>}
            </figure>
          );
        }
        if ((kind === "audio" || kind === "voice") && isSafeUrl(b.url)) {
          return (
            <div key={idx} className="rich-media-card">
              {b.caption && <div className="muted" style={{ marginBottom: 4 }}>{b.caption}</div>}
              <audio controls src={b.url} style={{ width: "100%" }} />
            </div>
          );
        }
        if ((kind === "file" || kind === "doc") && isSafeUrl(b.url)) {
          return (
            <a key={idx} href={b.url} download={b.filename || true} target="_blank" rel="noopener noreferrer" className="rich-file-card">
              <span>📄 {b.filename || "Download document"}</span>
              {b.mime_type && <span className="pill">{b.mime_type}</span>}
            </a>
          );
        }
        if (kind === "chart" || kind === "graph") {
          return (
            <div key={idx} className="rich-code-wrap">
              <div className="rich-code-lang">{b.title || "Clinical Graph / Chart"}</div>
              <pre className="rich-pre"><code>{typeof b.content === "string" ? b.content : JSON.stringify(b.content, null, 2)}</code></pre>
            </div>
          );
        }
        return <MarkdownBlock key={idx} content={b.content ?? b.text ?? ""} />;
      })}
    </div>
  );
}
