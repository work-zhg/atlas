"use client";

import Link from "next/link";
import { type ComponentProps, isValidElement, memo, type ReactNode, useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeKatex from "rehype-katex";
import rehypeRaw from "rehype-raw";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import rehypeSlug from "rehype-slug";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

import { t } from "@/i18n";
import { rawUrl } from "@/lib/api";
import { fileHref, resolveLink } from "@/lib/paths";
import type { Tree } from "@/lib/types";

import { Mermaid } from "./Mermaid";
import styles from "./preview.module.css";

const schema = {
  ...defaultSchema,
  attributes: {
    ...defaultSchema.attributes,
    code: [["className", /^language-./, "math-inline", "math-display"] as [string, ...(string | RegExp)[]]],
  },
  protocols: { ...defaultSchema.protocols, href: ["http", "https", "mailto"], src: ["http", "https"] },
};

const CLOBBER = "user-content-";

export function scrollToAnchor(id: string): void {
  const found = document.getElementById(id) ?? document.getElementById(CLOBBER + id);
  found?.scrollIntoView({ block: "start" });
}

function chartOf(children: ReactNode): string | null {
  if (!isValidElement<{ className?: string; children?: ReactNode }>(children)) return null;
  const { className = "", children: code } = children.props;
  return /(^|\s)language-mermaid(\s|$)/.test(className) ? String(code) : null;
}

function componentsFor(project: string, path: string, tree: Pick<Tree, "commit" | "files">): Components {
  const files = new Map(tree.files.map((f) => [f.path, f]));
  return {
    a: ({ href = "", children }) => {
      const to = resolveLink(path, href);
      if (to.kind === "outside")
        return (
          <a href={href} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
        );
      if (to.kind === "anchor")
        return (
          <a
            href={`#${to.id}`}
            onClick={(e) => {
              e.preventDefault();
              scrollToAnchor(to.id);
            }}
          >
            {children}
          </a>
        );
      if (!files.has(to.path))
        return (
          <span className={styles.dead} title={t("markdown.missingFile")}>
            {children}
          </span>
        );
      return <Link href={fileHref(project, to.path) + (to.id && `#${encodeURIComponent(to.id)}`)}>{children}</Link>;
    },
    img: ({ src, alt = "", width, height }) => {
      const from = typeof src === "string" ? src : "";
      const to = resolveLink(path, from);
      if (to.kind === "file" && files.get(to.path)?.kind === "image")
        return <img src={rawUrl(project, to.path, tree.commit)} alt={alt} width={width} height={height} loading="lazy" />;
      if (to.kind === "outside")
        return (
          <a href={from} target="_blank" rel="noopener noreferrer">
            {t("markdown.image", { alt: alt || from })}
          </a>
        );
      return <span className={styles.dead} title={t("markdown.missingImage")}>{alt || from}</span>;
    },
    pre: ({ children, node: _node, ...rest }: ComponentProps<"pre"> & { node?: unknown }) => {
      const chart = chartOf(children);
      return chart === null ? <pre {...rest}>{children}</pre> : <Mermaid code={chart} />;
    },
  };
}

export const MarkdownView = memo(function MarkdownView({ project, path, tree, body }: { project: string; path: string; tree: Tree; body: string }) {
  const { commit, files } = tree;
  const components = useMemo(() => componentsFor(project, path, { commit, files }), [project, path, commit, files]);
  if (!body.trim()) return <p className="wk-muted">{t("markdown.empty")}</p>;
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, [remarkMath, { singleDollarTextMath: false }]]}
      remarkRehypeOptions={{ clobberPrefix: "" }}
      rehypePlugins={[rehypeRaw, [rehypeSanitize, schema], rehypeSlug, [rehypeKatex, { strict: "ignore" }], rehypeHighlight]}
      components={components}
    >
      {body}
    </ReactMarkdown>
  );
});
