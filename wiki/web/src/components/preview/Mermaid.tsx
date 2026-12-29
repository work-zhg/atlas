"use client";

import { useEffect, useId, useState } from "react";

import { loadScript } from "@/lib/vendor";

import styles from "./preview.module.css";

type Library = typeof import("mermaid").default;

let library: Promise<Library> | undefined;

function load(): Promise<Library> {
  library ??= loadScript("mermaid.js").then((): Library => {
    const { mermaid } = window as unknown as { mermaid: Library };
    mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral", fontFamily: "inherit", suppressErrorRendering: true });
    return mermaid;
  });
  return library;
}

export function Mermaid({ code }: { code: string }) {
  const id = `chart-${useId().replace(/[^\w-]/g, "")}`;
  const [svg, setSvg] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let gone = false;
    setFailed(false);
    load()
      .then((mermaid) => mermaid.render(id, code))
      .then(
        (made) => !gone && setSvg(made.svg),
        () => !gone && setFailed(true),
      );
    return () => {
      gone = true;
    };
  }, [id, code]);
  if (failed)
    return (
      <pre>
        <code>{code}</code>
      </pre>
    );
  return <div className={styles.chart} dangerouslySetInnerHTML={{ __html: svg }} />;
}
