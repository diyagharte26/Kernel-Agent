import { memo, useRef, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { CopyAct } from "./ui";

/* A code block with a copy button in its corner. What is copied is what is shown. */
function Pre({ children }: { children?: ReactNode }) {
  const ref = useRef<HTMLPreElement>(null);
  return (
    <div className="codeblock group/code relative">
      <pre ref={ref}>{children}</pre>
      <CopyAct label="Copy code" text={() => (ref.current?.innerText ?? "").replace(/\n$/, "")}
        className="absolute top-1.5 right-1.5 bg-code opacity-0 transition-opacity duration-150 ease-out group-hover/code:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100" />
    </div>
  );
}

/* Text written by the model. Raw HTML in it is not rendered; links open in a new tab and only for http(s). */
export const Markdown = memo(function Markdown({ text, className = "" }: { text: string; className?: string }) {
  return (
    <div className={`md min-w-0 break-words ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) =>
            href && /^https?:\/\//.test(href)
              ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
              : <span>{children}</span>,
          pre: ({ children }) => <Pre>{children}</Pre>,
        }}>
        {text}
      </ReactMarkdown>
    </div>
  );
});
