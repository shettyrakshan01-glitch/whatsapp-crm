"use client";

import React from "react";

/**
 * Safely parses WhatsApp formatting (*bold*, _italic_, ~strike~, `code`)
 * as well as Markdown **bold** into React elements with no HTML injection.
 */
export function FormattedWhatsAppText({
  text,
  className = "",
}: {
  text: string;
  className?: string;
}) {
  const tokenRegex = /(\*\*[^*\n]+\*\*|\*[^*\n]+\*|_[^_\n]+_|~[^~\n]+~|`[^`\n]+`)/g;

  const renderLine = (line: string, lineIdx: number) => {
    const parts: React.ReactNode[] = [];
    let lastIndex = 0;
    let match: RegExpExecArray | null;
    tokenRegex.lastIndex = 0;

    while ((match = tokenRegex.exec(line)) !== null) {
      if (match.index > lastIndex) {
        parts.push(line.slice(lastIndex, match.index));
      }
      const token = match[0];
      const key = `${lineIdx}-${match.index}`;
      if (token.startsWith("**") && token.endsWith("**")) {
        parts.push(
          <strong key={key} className="font-bold">
            {token.slice(2, -2)}
          </strong>
        );
      } else if (token.startsWith("*") && token.endsWith("*")) {
        parts.push(
          <strong key={key} className="font-bold">
            {token.slice(1, -1)}
          </strong>
        );
      } else if (token.startsWith("_") && token.endsWith("_")) {
        parts.push(
          <em key={key} className="italic">
            {token.slice(1, -1)}
          </em>
        );
      } else if (token.startsWith("~") && token.endsWith("~")) {
        parts.push(
          <del key={key} className="line-through">
            {token.slice(1, -1)}
          </del>
        );
      } else if (token.startsWith("`") && token.endsWith("`")) {
        parts.push(
          <code
            key={key}
            className="px-1 py-0.5 rounded bg-black/10 dark:bg-white/10 font-mono text-[11px]"
          >
            {token.slice(1, -1)}
          </code>
        );
      }
      lastIndex = tokenRegex.lastIndex;
    }

    if (lastIndex < line.length) {
      parts.push(line.slice(lastIndex));
    }

    return (
      <React.Fragment key={lineIdx}>
        {parts}
        {lineIdx < lines.length - 1 ? "\n" : null}
      </React.Fragment>
    );
  };

  const lines = text.split("\n");
  return (
    <span className={`whitespace-pre-wrap ${className}`}>
      {lines.map((line, i) => renderLine(line, i))}
    </span>
  );
}
