"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Spin } from "antd";
import type { PDFDocumentProxy, RenderTask, TextLayer } from "pdfjs-dist";
import { type CSSProperties, useEffect, useRef, useState } from "react";

import { usePdf } from "@/lib/hooks";
import type { Preview } from "@/lib/types";
import { vendorUrl } from "@/lib/vendor";

import styles from "./preview.module.css";

type Pdfjs = typeof import("pdfjs-dist");

const MAX_PX = 900;
const NEAR = "1200px 0px";
const MAX_RATIO = 2;

let library: Promise<Pdfjs> | undefined;

function load(): Promise<Pdfjs> {
  library ??= (import(/* webpackIgnore: true */ vendorUrl("pdf.js")) as Promise<Pdfjs>).then(
    (pdfjs) => {
      pdfjs.GlobalWorkerOptions.workerSrc = vendorUrl("pdf.worker.js");
      return pdfjs;
    },
    () => {
      library = undefined;
      throw new ApiError(0, "UNREACHABLE", "预览组件加载失败，请刷新页面重试");
    },
  );
  return library;
}

interface Opened {
  pdfjs: Pdfjs;
  doc: PDFDocumentProxy;
  ratio: number;
}

async function open(blob: Blob): Promise<Opened> {
  const [pdfjs, data] = await Promise.all([load(), blob.arrayBuffer()]);
  const doc = await pdfjs.getDocument({
    data,
    cMapUrl: vendorUrl("cmaps/"),
    standardFontDataUrl: vendorUrl("standard_fonts/"),
    wasmUrl: vendorUrl("wasm/"),
    iccUrl: vendorUrl("iccs/"),
  }).promise;
  const { width, height } = (await doc.getPage(1)).getViewport({ scale: 1 });
  return { pdfjs, doc, ratio: width / height };
}

export function PdfView({ project, preview }: { project: string; preview: Preview }) {
  const file = usePdf(project, preview);
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [broken, setBroken] = useState<ApiError | null>(null);
  const blob = file.data;

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(([entry]) => setWidth(Math.min(MAX_PX, Math.floor(entry!.contentRect.width))));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);

  useEffect(() => {
    if (!blob) return;
    let gone = false;
    let doc: PDFDocumentProxy | undefined;
    setBroken(null);
    open(blob).then(
      (made) => {
        doc = made.doc;
        if (gone) void doc.destroy();
        else setOpened(made);
      },
      (e: unknown) => !gone && setBroken(e instanceof ApiError ? e : new ApiError(422, "BROKEN", "无法预览：文件已加密或损坏，请下载后查看")),
    );
    return () => {
      gone = true;
      setOpened(null);
      void doc?.destroy();
    };
  }, [blob]);

  return (
    <div className={styles.desk}>
      <div ref={box} className={styles.pages}>
        {file.isLoadingError ? (
          <Alert type="error" showIcon message={errorText(file.error)} />
        ) : broken ? (
          <Alert type="error" showIcon message={errorText(broken)} />
        ) : !opened || !width ? (
          <Spin style={{ display: "block", margin: "120px auto" }} />
        ) : (
          Array.from({ length: opened.doc.numPages }, (_, i) => <Page key={i} opened={opened} number={i + 1} width={width} />)
        )}
      </div>
    </div>
  );
}

function Page({ opened, number, width }: { opened: Opened; number: number; width: number }) {
  const { pdfjs, doc } = opened;
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const text = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  const [ratio, setRatio] = useState(opened.ratio);
  const [scale, setScale] = useState(1);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new IntersectionObserver(([entry]) => setNear(entry!.isIntersecting), { root: el.closest("main"), rootMargin: NEAR });
    seen.observe(el);
    return () => seen.disconnect();
  }, []);

  useEffect(() => {
    if (!near) return;
    let gone = false;
    let drawing: RenderTask | undefined;
    let layer: TextLayer | undefined;
    const draw = async () => {
      const page = await doc.getPage(number);
      const size = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: width / size.width });
      if (gone || !canvas.current || !text.current) return;
      setRatio(size.width / size.height);
      setScale(viewport.scale);
      const dense = Math.min(MAX_RATIO, window.devicePixelRatio || 1);
      canvas.current.width = Math.floor(viewport.width * dense);
      canvas.current.height = Math.floor(viewport.height * dense);
      drawing = page.render({ canvas: canvas.current, viewport, transform: [dense, 0, 0, dense, 0, 0] });
      await drawing.promise;
      if (gone) return;
      text.current.replaceChildren();
      layer = new pdfjs.TextLayer({ textContentSource: page.streamTextContent(), container: text.current, viewport });
      await layer.render();
    };
    draw().catch(() => undefined);
    return () => {
      gone = true;
      drawing?.cancel();
      layer?.cancel();
    };
  }, [near, pdfjs, doc, number, width]);

  return (
    <div>
      <div ref={box} className={styles.page} style={{ width, height: Math.round(width / ratio), "--total-scale-factor": scale } as CSSProperties}>
        {near && (
          <>
            <canvas ref={canvas} />
            <div ref={text} className={styles.pageText} />
          </>
        )}
      </div>
      <div className={styles.pageNumber}>
        第 {number} 页，共 {doc.numPages} 页
      </div>
    </div>
  );
}
