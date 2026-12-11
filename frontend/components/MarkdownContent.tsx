"use client";

import React, { type ReactNode } from "react";

function safeHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:";
  } catch {
    return false;
  }
}

function inline(text: string, keyPrefix: string): ReactNode[] {
  const token = new RegExp("(!\\[([^\\]]*)\\]\\((https?:\\/\\/[^)\\s]+)\\)|\\[([^\\]]+)\\]\\((https?:\\/\\/[^)\\s]+)\\)|(https?:\\/\\/[^\\s<>()]+)|\\*\\*([^*]+)\\*\\*|\\*([^*]+)\\*|(\\x60[^\\x60]+\\x60))", "g");
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = token.exec(text)) !== null) {
    if (match.index > cursor) nodes.push(text.slice(cursor, match.index));
    const key = keyPrefix + "-" + index++;
    if (match[3] && safeHttpUrl(match[3])) {
      nodes.push(<span key={key} className="markdown-image-wrap"><img src={match[3]} alt={match[2] || "Illustration"} loading="lazy" referrerPolicy="no-referrer" className="markdown-image" />{match[2] && <span className="markdown-image-caption">{match[2]}</span>}</span>);
    } else if (match[5] && safeHttpUrl(match[5])) {
      nodes.push(<a key={key} href={match[5]} target="_blank" rel="noopener noreferrer" className="markdown-link">{match[4]}</a>);
    } else if (match[6] && safeHttpUrl(match[6].replace(/[.,;!?]+$/, ""))) {
      const url = match[6].replace(/[.,;!?]+$/, "");
      nodes.push(<a key={key} href={url} target="_blank" rel="noopener noreferrer" className="markdown-link">{url}</a>);
      if (url !== match[6]) nodes.push(match[6].slice(url.length));
    } else if (match[7]) nodes.push(<strong key={key}>{match[7]}</strong>);
    else if (match[8]) nodes.push(<em key={key}>{match[8]}</em>);
    else if (match[9]) nodes.push(<code key={key} className="markdown-inline-code">{match[9].slice(1, -1)}</code>);
    else nodes.push(match[0]);
    cursor = token.lastIndex;
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

function collectSources(content: string) {
  const found = new Map<string, { url: string; domain: string; label: string }>();
  const pattern = /\\[([^\\]]+)\\]\\((https?:\\/\\/[^)\\s]+)\\)|(https?:\\/\\/[^\\s<>()]+)/g;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(content)) !== null) {
    const rawUrl = (match[2] || match[3] || "").replace(/[.,;!?]+$/, "");
    if (!safeHttpUrl(rawUrl)) continue;
    try {
      const parsed = new URL(rawUrl);
      const domain = parsed.hostname.replace(/^www\\./, "");
      if (["localhost", "127.0.0.1"].includes(domain)) continue;
      if (!found.has(domain)) found.set(domain, { url: rawUrl, domain, label: match[1]?.trim() || domain });
    } catch { /* Ignore malformed URLs. */ }
  }
  return [...found.values()];
}

export function MarkdownContent({ content, showSources = false }: { content: string; showSources?: boolean }) {
  const lines = content.replace(/\\r\\n/g, "\\n").split("\\n");
  const blocks: ReactNode[] = [];
  let paragraph: string[] = [];
  let list: Array<{ text: string; checked?: boolean }> = [];
  let listType: "ul" | "ol" | null = null;
  let code: string[] = [];
  let inCode = false;

  const flushParagraph = () => {
    if (!paragraph.length) return;
    blocks.push(<p key={"p-" + blocks.length} className="markdown-paragraph">{inline(paragraph.join(" "), "p-" + blocks.length)}</p>);
    paragraph = [];
  };
  const flushList = () => {
    if (!listType || !list.length) return;
    const Tag = listType;
    blocks.push(
      <Tag key={"list-" + blocks.length} className="markdown-list">
        {list.map((item, index) => (
          <li key={index} className={item.checked !== undefined ? "markdown-check-item" : ""}>
            {item.checked !== undefined && <span className={item.checked ? "markdown-check checked" : "markdown-check"} aria-label={item.checked ? "Validé" : "À faire"}>{item.checked ? "✓" : ""}</span>}
            <span>{inline(item.text, "li-" + blocks.length + "-" + index)}</span>
          </li>
        ))}
      </Tag>
    );
    list = [];
    listType = null;
  };

  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const line = lines[lineIndex];
    if (line.trim().startsWith("\x60\x60\x60")) {
      flushParagraph(); flushList();
      if (inCode) {
        blocks.push(<pre key={"code-" + blocks.length} className="markdown-code"><code>{code.join("\\n")}</code></pre>);
        code = []; inCode = false;
      } else inCode = true;
      continue;
    }
    if (inCode) { code.push(line); continue; }

    const heading = /^(#{1,3})\\s+(.+)$/.exec(line);
    if (heading) {
      flushParagraph(); flushList();
      const level = heading[1].length;
      const style = { margin: level === 1 ? "22px 0 10px" : level === 2 ? "19px 0 8px" : "15px 0 7px", lineHeight: 1.28, fontSize: level === 1 ? 24 : level === 2 ? 19 : 16, fontWeight: 750 as const };
      blocks.push(React.createElement(level === 1 ? "h2" : level === 2 ? "h3" : "h4", { key: "h-" + blocks.length, className: "markdown-heading", style }, ...inline(heading[2], "h-" + blocks.length)));
      continue;
    }

    if (/^\\s*(---+|___+|\\*\\*\\*+)\\s*$/.test(line)) {
      flushParagraph(); flushList();
      blocks.push(<hr key={"hr-" + blocks.length} className="markdown-divider" />);
      continue;
    }

    const check = /^\\s*[-*]\\s+\\[([ xX])\\]\\s+(.+)$/.exec(line);
    const unordered = /^\\s*[-*]\\s+(.+)$/.exec(line);
    const ordered = /^\\s*\\d+[.)]\\s+(.+)$/.exec(line);
    if (check || unordered || ordered) {
      flushParagraph();
      const nextType = ordered ? "ol" : "ul";
      if (listType && listType !== nextType) flushList();
      listType = nextType;
      if (check) list.push({ text: check[2], checked: check[1].toLowerCase() === "x" });
      else list.push({ text: (unordered || ordered)![1] });
      continue;
    }

    const tableSeparator = lines[lineIndex + 1] || "";
    if (line.includes("|") && /^\\s*\\|?\\s*:?-{3,}:?\\s*(\\|\\s*:?-{3,}:?\\s*)+\\|?\\s*$/.test(tableSeparator)) {
      flushParagraph(); flushList();
      const cells = (value: string) => value.trim().replace(/^\\|/, "").replace(/\\|$/, "").split("|").map((cell) => cell.trim());
      const headers = cells(line);
      const rows: string[][] = [];
      lineIndex += 2;
      while (lineIndex < lines.length && lines[lineIndex].includes("|") && lines[lineIndex].trim()) { rows.push(cells(lines[lineIndex])); lineIndex += 1; }
      lineIndex -= 1;
      blocks.push(<div key={"table-" + blocks.length} className="markdown-table-wrap"><table className="markdown-table"><thead><tr>{headers.map((cell, index) => <th key={index}>{inline(cell, "th-" + blocks.length + "-" + index)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex}>{inline(row[cellIndex] || "", "td-" + blocks.length + "-" + rowIndex + "-" + cellIndex)}</td>)}</tr>)}</tbody></table></div>);
      continue;
    }

    if (line.startsWith("> ")) {
      flushParagraph(); flushList();
      blocks.push(<blockquote key={"q-" + blocks.length} className="markdown-quote">{inline(line.slice(2), "q-" + blocks.length)}</blockquote>);
      continue;
    }
    if (!line.trim()) { flushParagraph(); flushList(); continue; }
    flushList();
    paragraph.push(line.trim());
  }
  flushParagraph(); flushList();
  if (inCode && code.length) blocks.push(<pre key="code-final" className="markdown-code"><code>{code.join("\\n")}</code></pre>);

  const sources = showSources ? collectSources(content) : [];
  return (
    <div className="markdown-content">
      {blocks}
      {sources.length > 0 && (
        <section className="answer-sources" aria-label="Sources consultées">
          <div className="answer-sources-heading"><span className="answer-sources-icon">◉</span><strong>Sources</strong><span className="answer-sources-count">{sources.length}</span></div>
          <div className="answer-sources-list">
            {sources.map((source) => (
              <a key={source.domain} href={source.url} target="_blank" rel="noopener noreferrer" className="answer-source-chip" title={source.label}>
                <img src={"https://www.google.com/s2/favicons?domain=" + encodeURIComponent(source.domain) + "&sz=64"} alt="" loading="lazy" />
                <span>{source.domain}</span><span className="answer-source-open">↗</span>
              </a>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
