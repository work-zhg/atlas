"use client";

import { type ComponentProps, isValidElement, type ReactNode, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import remarkGfm from "remark-gfm";

import { copyText } from "../lib/clipboard";
import { Icon } from "./Icon";
import styles from "./markdown.module.css";

/**
 * ★ 模型输出一律视为不可信内容（文档 §14）。
 *
 * react-markdown 默认不渲染原始 HTML，但只要将来有人手滑加了
 * rehype-raw，防线就没了 —— 所以显式挂 rehype-sanitize，把安全策略
 * 写在代码里而不是依赖某个默认值。
 *
 * 白名单在 defaultSchema 基础上收紧：
 *   · 不放行 img（模型可以借外链图片做像素追踪）
 *   · a 强制 target=_blank + rel=noopener，且只允许 http/https/mailto
 *
 * 语法高亮（rehype-highlight）排在清洗之后：它只给代码加 hljs-* 的 span，不引入外来内容。
 */
const schema = {
  ...defaultSchema,
  tagNames: (defaultSchema.tagNames ?? []).filter((t) => t !== "img"),
  attributes: {
    ...defaultSchema.attributes,
    a: [...(defaultSchema.attributes?.a ?? []), "target", "rel"],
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
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeSanitize, schema], rehypeHighlight]}
        components={{
          a: ({ href, children: inner }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {inner}
            </a>
          ),
          pre: CodeBlock,
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

/** 代码块的语言：markdown 的 ```python 变成 code 上的 language-python 类名 */
function languageOf(children: ReactNode): string {
  if (!isValidElement<{ className?: string }>(children)) return "";
  const cls = children.props.className ?? "";
  return /(?:^|\s)language-([\w+#-]+)/.exec(cls)?.[1] ?? "";
}

/** 代码块：右上角显示语言、一键复制（产品走查 2026-12-17 #5） */
function CodeBlock({ children, node: _node, ...rest }: ComponentProps<"pre"> & { node?: unknown }) {
  const ref = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);
  const lang = languageOf(children);
  const copy = async () => {
    // 高亮后代码是一堆 span：取渲染出来的文字，和用户看到的一模一样
    if (await copyText(ref.current?.innerText ?? "")) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };
  return (
    <div className={styles.codeBlock}>
      <div className={styles.codeHead}>
        <span>{lang}</span>
        <button type="button" className={styles.codeCopy} onClick={() => void copy()} aria-label="复制代码">
          <Icon name={copied ? "check" : "copy"} size={13} />
          {copied ? "已复制" : "复制"}
        </button>
      </div>
      <pre ref={ref} {...rest}>
        {children}
      </pre>
    </div>
  );
}
