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
  const token = String.raw\`(!\[([^\]]*)\]\((https?:\/\/[^)\s]+)\)|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|(https?:\/\/[^\s<>()]+)|\*\*([^*]+)\*\*|\*([^*]+)\*|(\x60[^\x60]+\x60))\`;
  const pattern = new RegExp(token, "g");
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > cursor) nodes.push(text.slice(cursor, match.index));
    const key = keyPrefix + "-" + index++;
    if (match[3] && safeHttpUrl(match[3])) {
      nodes.push(<span key={key} style={{ display: "block", margin: "12px 0" }}><img src={match[3]} alt={match[2] || "Illustration"} loading="lazy" referrerPolicy="no-referrer" style={{ display: "block", width: "100%", maxWidth: 720, maxHeight: 420, objectFit: "contain", borderRadius: 12, border: "1px solid var(--border-soft)" }} />{match[2] && <span style={{ display: "block", marginTop: 5, fontSize: 11, color: "var(--text-muted)" }}>{match[2]}</span>}</span>);
    } else if (match[5] && safeHttpUrl(match[5])) {
      nodes.push(<a key={key} href={match[5]} target="_blank" rel="noopener noreferrer" style={{ color: "var(--accent-strong)", textDecoration: "underline", textUnderlineOffset: 3 }}>{match[4]}</a>);
    } else if (match[6] && safeHttpUrl(match[6].replace(/[.,;!?]+$/, ""))) {
      const url = match[6].replace(/[.,;!?]+$/, "");
      nodes.push(<a key={key} href={url} target="_blank" rel="noopener noreferrer" style={{ color: "var(--accent-strong)", textDecoration: "underline", textUnderlineOffset: 3 }}>{url}</a>);
      if (url !== match[6]) nodes.push(match[6].slice(url.length));
    } else if (match[7]) nodes.push(<strong key={key}>{match[7]}</strong>);
    else if (match[8]) nodes.push(<em key={key}>{match[8]}</em>);
    else if (match[9]) nodes.push(<code key={key} style={{ padding: "2px 5px", borderRadius: 5, background: "var(--bg-raised)", fontSize: "0.92em" }}>{match[9].slice(1, -1)}</code>);
    else nodes.push(match[0]);
    cursor = pattern.lastIndex;
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

export function MarkdownContent({ content }: { content: string }) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let paragraph: string[] = [];
  let list: string[] = [];
  let listType: "ul" | "ol" | null = null;
  let code: string[] = [];
  let inCode = false;

  const flushParagraph = () => {
    if (!paragraph.length) return;
    blocks.push(<p key={"p-" + blocks.length} style={{ margin: "0 0 10px", lineHeight: 1.68 }}>{inline(paragraph.join(" "), "p-" + blocks.length)}</p>);
    paragraph = [];
  };
  const flushList = () => {
    if (!listType || !list.length) return;
    const Tag = listType;
    blocks.push(
      <Tag key={"list-" + blocks.length} style={{ margin: "4px 0 12px", paddingLeft: 22, lineHeight: 1.65 }}>
        {list.map((item, index) => <li key={index} style={{ paddingLeft: 3, marginBottom: 3 }}>{inline(item, "li-" + blocks.length + "-" + index)}</li>)}
      </Tag>
    );
    list = [];
    listType = null;
  };

  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const line = lines[lineIndex];
    if (line.trim().startsWith("```")) {
      flushParagraph();
      flushList();
      if (inCode) {
        blocks.push(<pre key={"code-" + blocks.length} style={{ margin: "8px 0 12px", padding: 12, overflowX: "auto", borderRadius: 9, background: "var(--bg-raised)", fontSize: 12.5, lineHeight: 1.55 }}><code>{code.join("\n")}</code></pre>);
        code = [];
        inCode = false;
      } else {
        inCode = true;
      }
      continue;
    }
    if (inCode) {
      code.push(line);
      continue;
    }
    const heading = /^(#{1,3})\s+(.+)$/.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const level = heading[1].length;
      const style = { margin: level === 1 ? "15px 0 8px" : "12px 0 6px", lineHeight: 1.3, fontSize: level === 1 ? 20 : level === 2 ? 17 : 15, fontWeight: 700 as const };
      blocks.push(React.createElement(level === 1 ? "h2" : level === 2 ? "h3" : "h4", { key: "h-" + blocks.length, style }, ...inline(heading[2], "h-" + blocks.length)));
      continue;
    }
    const unordered = /^\s*[-*]\s+(.+)$/.exec(line);
    const ordered = /^\s*\d+[.)]\s+(.+)$/.exec(line);
    if (unordered || ordered) {
      flushParagraph();
      const nextType = unordered ? "ul" : "ol";
      if (listType && listType !== nextType) flushList();
      listType = nextType;
      list.push((unordered || ordered)![1]);
      continue;
    }
    const tableSeparator = lines[lineIndex + 1] || "";
    if (line.includes("|") && /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(tableSeparator)) {
      flushParagraph();
      flushList();
      const cells = (value: string) => value.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
      const headers = cells(line);
      const rows: string[][] = [];
      lineIndex += 2;
      while (lineIndex < lines.length && lines[lineIndex].includes("|") && lines[lineIndex].trim()) {
        rows.push(cells(lines[lineIndex]));
        lineIndex += 1;
      }
      lineIndex -= 1;
      blocks.push(
        <div key={"table-" + blocks.length} style={{ overflowX: "auto", margin: "8px 0 14px" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12.5, lineHeight: 1.5 }}>
            <thead><tr>{headers.map((cell, index) => <th key={index} style={{ textAlign: "left", padding: "8px 9px", borderBottom: "1px solid var(--border)", background: "var(--bg-raised)", fontWeight: 650 }}>{inline(cell, "th-" + blocks.length + "-" + index)}</th>)}</tr></thead>
            <tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex} style={{ verticalAlign: "top", padding: "8px 9px", borderBottom: "1px solid var(--border-soft)" }}>{inline(row[cellIndex] || "", "td-" + blocks.length + "-" + rowIndex + "-" + cellIndex)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      );
      continue;
    }
    if (line.startsWith("> ")) {
      flushParagraph();
      flushList();
      blocks.push(<blockquote key={"q-" + blocks.length} style={{ margin: "8px 0 12px", padding: "3px 0 3px 12px", borderLeft: "3px solid var(--accent-strong)", color: "var(--text-muted)" }}>{inline(line.slice(2), "q-" + blocks.length)}</blockquote>);
      continue;
    }
    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }
    flushList();
    paragraph.push(line.trim());
  }
  flushParagraph();
  flushList();
  if (inCode && code.length) blocks.push(<pre key={"code-final"}><code>{code.join("\n")}</code></pre>);
  return <div style={{ overflowWrap: "anywhere" }}>{blocks}</div>;
}
