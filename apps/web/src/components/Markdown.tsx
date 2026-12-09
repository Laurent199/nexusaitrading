"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** The assistant occasionally emits backslash-escaped asterisks (\*). */
function normalize(src: string): string {
  return src.replace(/\\\*/g, "*");
}

const components = {
  h1: ({ children }: { children?: React.ReactNode }) => (
    <div className="mb-1 mt-2 text-sm font-bold text-nexus-text">{children}</div>
  ),
  h2: ({ children }: { children?: React.ReactNode }) => (
    <div className="mb-1 mt-2 text-[13px] font-bold text-nexus-text">{children}</div>
  ),
  h3: ({ children }: { children?: React.ReactNode }) => (
    <div className="mb-1 mt-1.5 text-xs font-bold text-nexus-text">{children}</div>
  ),
  p: ({ children }: { children?: React.ReactNode }) => (
    <p className="my-1 leading-relaxed">{children}</p>
  ),
  strong: ({ children }: { children?: React.ReactNode }) => (
    <strong className="font-semibold text-nexus-text">{children}</strong>
  ),
  ul: ({ children }: { children?: React.ReactNode }) => (
    <ul className="my-1 list-disc space-y-0.5 pl-4">{children}</ul>
  ),
  ol: ({ children }: { children?: React.ReactNode }) => (
    <ol className="my-1 list-decimal space-y-0.5 pl-4">{children}</ol>
  ),
  li: ({ children }: { children?: React.ReactNode }) => <li>{children}</li>,
  table: ({ children }: { children?: React.ReactNode }) => (
    <div className="my-2 overflow-x-auto">
      <table className="w-full border-collapse text-[11px]">{children}</table>
    </div>
  ),
  thead: ({ children }: { children?: React.ReactNode }) => (
    <thead className="bg-nexus-border/40">{children}</thead>
  ),
  th: ({ children }: { children?: React.ReactNode }) => (
    <th className="border border-nexus-border/60 px-2 py-1 text-left font-semibold text-nexus-text">
      {children}
    </th>
  ),
  td: ({ children }: { children?: React.ReactNode }) => (
    <td className="border border-nexus-border/40 px-2 py-1 align-top text-nexus-muted">
      {children}
    </td>
  ),
  code: ({ children }: { children?: React.ReactNode }) => (
    <code className="rounded bg-nexus-border/50 px-1 py-0.5 font-mono text-[11px] text-bull">
      {children}
    </code>
  ),
  hr: () => <hr className="my-2 border-nexus-border/60" />,
};

export default function Markdown({ content }: { content: string }) {
  return (
    <div className="text-xs text-nexus-muted">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {normalize(content)}
      </ReactMarkdown>
    </div>
  );
}
