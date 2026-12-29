"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Spin } from "antd";
import type { PDFDocumentProxy, RenderTask, TextLayer } from "pdfjs-dist";
import { type CSSProperties, useEffect, useRef, useState } from "react";

import { t } from "@/i18n";
import { placeOf, showCited } from "@/lib/cite";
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
      throw new ApiError(0, "UNREACHABLE", t("pdf.viewerFailed"));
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

async function pageWith(doc: PDFDocumentProxy, quote: string): Promise<number | null> {
  for (let number = 1; number <= doc.numPages; number++) {
    const { items } = await (await doc.getPage(number)).getTextContent();
    if (placeOf(items.map((item) => ("str" in item ? item.str : "")), quote)) return number;
  }
  return null;
}

export function PdfView({ project, preview, cited }: { project: string; preview: Preview; cited?: string }) {
  const file = usePdf(project, preview);
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [broken, setBroken] = useState<ApiError | null>(null);
  const [citedOn, setCitedOn] = useState<number | null>(null);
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
      (e: unknown) => !gone && setBroken(e instanceof ApiError ? e : new ApiError(422, "BROKEN", t("pdf.broken"))),
    );
    return () => {
      gone = true;
      setOpened(null);
      void doc?.destroy();
    };
  }, [blob]);

  useEffect(() => {
    if (!opened || !cited) return;
    let gone = false;
    pageWith(opened.doc, cited).then(
      (number) => !gone && setCitedOn(number),
      () => undefined,
    );
    return () => {
      gone = true;
    };
  }, [opened, cited]);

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
          Array.from({ length: opened.doc.numPages }, (_, i) => <Page key={i} opened={opened} number={i + 1} width={width} cited={citedOn === i + 1 ? cited : undefined} />)
        )}
      </div>
    </div>
  );
}

function Page({ opened, number, width, cited }: { opened: Opened; number: number; width: number; cited?: string }) {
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
    if (cited) box.current?.scrollIntoView({ block: "start" });
  }, [cited]);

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
      if (!gone && cited && text.current) showCited(text.current, cited);
    };
    draw().catch(() => undefined);
    return () => {
      gone = true;
      drawing?.cancel();
      layer?.cancel();
    };
  }, [near, pdfjs, doc, number, width, cited]);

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
        {t("pdf.page", { number, total: doc.numPages })}
      </div>
    </div>
  );
}
