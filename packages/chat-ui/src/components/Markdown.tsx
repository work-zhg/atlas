"use client";

import { copyText, Icon } from "@atlas/ui";
import { type ComponentProps, isValidElement, type ReactNode, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeKatex from "rehype-katex";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

import "katex/dist/katex.min.css";

import { t } from "../i18n";
import { usePageLink } from "../references/chat";
import styles from "./markdown.module.css";

const schema = {
  ...defaultSchema,
  tagNames: (defaultSchema.tagNames ?? []).filter((t) => t !== "img"),
  attributes: {
    ...defaultSchema.attributes,
    a: [...(defaultSchema.attributes?.a ?? []), "target", "rel"],
    code: [["className", /^language-./, "math-inline", "math-display"] as [string, ...(string | RegExp)[]]],
  },
  protocols: {
    ...defaultSchema.protocols,
    href: ["http", "https", "mailto"],
  },
};

export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, [remarkMath, { singleDollarTextMath: false }]]}
        rehypePlugins={[[rehypeSanitize, schema], [rehypeKatex, { strict: "ignore" }], rehypeHighlight]}
        components={{
          a: PageLink,
          pre: CodeBlock,
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

function PageLink({ href, children }: { href?: string; children?: ReactNode }) {
  return <a {...usePageLink()(href)}>{children}</a>;
}

function languageOf(children: ReactNode): string {
  if (!isValidElement<{ className?: string }>(children)) return "";
  const cls = children.props.className ?? "";
  return /(?:^|\s)language-([\w+#-]+)/.exec(cls)?.[1] ?? "";
}

function CodeBlock({ children, node: _node, ...rest }: ComponentProps<"pre"> & { node?: unknown }) {
  const ref = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);
  const lang = languageOf(children);
  const copy = async () => {
    if (await copyText(ref.current?.innerText ?? "")) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };
  return (
    <div className={styles.codeBlock}>
      <div className={styles.codeHead}>
        <span>{lang}</span>
        <button type="button" className={styles.codeCopy} onClick={() => void copy()} aria-label={t("markdown.copyCode")}>
          <Icon name={copied ? "check" : "copy"} size={13} />
          {copied ? t("common.copied") : t("common.copy")}
        </button>
      </div>
      <pre ref={ref} {...rest}>
        {children}
      </pre>
    </div>
  );
}
