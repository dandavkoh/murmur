import { Fragment } from "react";

// ponytail: only paragraphs, "- " lists, **bold** and *italic* (what the summary prompt produces); a full parser if prompts grow.
const INLINE = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;

function Inline({ text }: { text: string }) {
  return text.split(INLINE).map((part, i) => {
    const key = `${i}:${part}`;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4)
      return <strong key={key}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2)
      return <em key={key}>{part.slice(1, -1)}</em>;
    return <Fragment key={key}>{part}</Fragment>;
  });
}

/** Renders text as React nodes only, never as HTML, so LLM output cannot inject markup. */
export function Markdown({ text }: { text: string }) {
  const blocks = text.trim().split(/\n{2,}/);
  return (
    <div className="space-y-3 leading-relaxed">
      {blocks.map((block) => {
        const lines = block.split("\n");
        if (lines.every((l) => /^\s*[-*] /.test(l))) {
          return (
            <ul key={block} className="list-disc space-y-1 pl-5">
              {lines.map((l) => (
                <li key={l}>
                  <Inline text={l.replace(/^\s*[-*] /, "")} />
                </li>
              ))}
            </ul>
          );
        }
        return (
          <p key={block}>
            <Inline text={lines.join(" ")} />
          </p>
        );
      })}
    </div>
  );
}
