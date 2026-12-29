"use client";

import { EmptyState, ErrorBox, FileIcon, Highlight, Icon, LoadMore, SearchInput, useDebounced } from "@atlas/ui";
import { baseOf, type ChatRef, type Folder, folderOf, folderTree } from "@atlas/web-core";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Spin } from "antd";
import { type ReactNode, useMemo, useState } from "react";

import { t } from "../i18n";
import type { Touched } from "./changed";
import { usePageLink } from "./chat";
import { Marks } from "./Marks";
import styles from "./references.module.css";
import { heldAs } from "./refs";
import type { ReferenceSource, SourceFile, SourceProject } from "./source";
import { sourceKey } from "./useChanges";
import type { References } from "./useReferences";

const USED = 20;
const OPEN_ALL_BELOW = 30;
const STEP = 18;
const FRESH_MS = 10_000;
const pad = (depth: number) => ({ paddingLeft: 6 + depth * STEP });

export interface DirectoryProps {
  source: ReferenceSource;
  references?: References;
  used: string[];
  touched: Touched[];
  actsAs?: string;
}

function Cite({ target, references }: { target: ChatRef; references: References | undefined }) {
  if (!references) return null;
  const { refs, add, remove } = references;
  const held = heldAs(refs, target);
  if (held === "above") return <span className={styles.included}>{t("reference.included")}</span>;
  const mine = refs.find((r) => r.system === target.system && r.item === target.item && !r.quote);
  return (
    <button type="button" className={styles.cite} aria-pressed={!!mine} aria-label={mine ? t("reference.remove", { name: target.name }) : t("reference.add", { name: target.name })} onClick={() => (mine ? remove(mine) : add(target))}>
      {mine && <Icon name="check" size={13} />}
      {mine ? t("reference.added") : t("reference.reference")}
    </button>
  );
}

function Row({ target, references, depth, top, children, meta }: { target: ChatRef; references?: References; depth: number; top?: boolean; children: ReactNode; meta?: ReactNode }) {
  const held = references && heldAs(references.refs, target) === "itself";
  return (
    <div className={styles.row} style={pad(depth)} data-held={held || undefined} data-top={top || undefined}>
      {children}
      {meta && <span className={styles.meta}>{meta}</span>}
      <Cite target={target} references={references} />
    </div>
  );
}

function Toggle({ open, onToggle, icon, name }: { open: boolean; onToggle: () => void; icon: ReactNode; name: string }) {
  return (
    <button type="button" className={styles.what} aria-expanded={open} title={name} onClick={onToggle}>
      <Icon name={open ? "down" : "right"} size={12} />
      {icon}
      <span className={styles.cut}>{name}</span>
    </button>
  );
}

const Dot = () => <i className={styles.dot} role="img" aria-label={t("change.changed")} title={t("change.changedInChat")} />;

interface BranchProps {
  source: ReferenceSource;
  references?: References;
  project: SourceProject;
  touched: Touched[];
  isOpen: (item: string, otherwise: boolean) => boolean;
  onToggle: (item: string, open: boolean) => void;
}

function FileRow({ file, depth, source, references, project, touched }: BranchProps & { file: SourceFile; depth: number }) {
  const pageLink = usePageLink();
  const change = touched.find((x) => x.file.path === file.path);
  return (
    <Row target={source.refOf(project, file.path)} references={references} depth={depth} meta={change && <Marks file={change.file} />}>
      <a className={styles.what} title={t("reference.viewIn", { source: source.name, path: file.path })} {...pageLink(source.link(project.id, file.path, change?.commit))}>
        <FileIcon kind={file.kind} path={file.path} size={15} />
        <span className={styles.cut}>{baseOf(file.path)}</span>
      </a>
    </Row>
  );
}

function Branch({ folder, depth, few, ...rest }: BranchProps & { folder: Folder<SourceFile>; depth: number; few: boolean }) {
  const { source, references, project, touched, isOpen, onToggle } = rest;
  return (
    <>
      {folder.folders.map((f) => {
        const target = source.refOf(project, `${f.path}/`);
        const changed = touched.some((x) => x.file.path.startsWith(`${f.path}/`));
        const open = isOpen(target.item, few || changed);
        return (
          <div key={f.path}>
            <Row target={target} references={references} depth={depth} meta={!open && changed && <Dot />}>
              <Toggle open={open} onToggle={() => onToggle(target.item, !open)} icon={<Icon name="folder" size={14} />} name={f.name} />
            </Row>
            {open && <Branch {...rest} folder={f} depth={depth + 1} few={few} />}
          </div>
        );
      })}
      {folder.files.map((f) => (
        <FileRow key={f.path} {...rest} file={f} depth={depth + 1} />
      ))}
    </>
  );
}

function ProjectFiles(props: BranchProps) {
  const { source, project, touched } = props;
  const files = useQuery({
    queryKey: sourceKey(source, "files", project.id, touched.at(-1)?.commit ?? ""),
    queryFn: ({ signal }) => source.files(project.id, signal),
    placeholderData: keepPreviousData,
    staleTime: FRESH_MS,
  });
  const tree = useMemo(() => {
    const all = files.data?.files ?? [];
    const home = all.find((f) => f.path === files.data?.home);
    return { home, root: folderTree(all.filter((f) => f !== home)), few: all.length < OPEN_ALL_BELOW };
  }, [files.data]);
  if (files.isLoadingError) return <ErrorBox error={files.error} onRetry={() => void files.refetch()} />;
  if (!files.data) return <Spin size="small" className={styles.loading} />;
  if (!files.data.files.length) return <div className={styles.nothing}>{t("reference.emptyProject")}</div>;
  return (
    <>
      {tree.home && <FileRow {...props} file={tree.home} depth={2} />}
      <Branch {...props} folder={tree.root} depth={1} few={tree.few} />
    </>
  );
}

function ProjectNode({ first, ...props }: BranchProps & { first: boolean }) {
  const { source, references, project, touched, isOpen, onToggle } = props;
  const target = source.refOf(project);
  const open = isOpen(target.item, first);
  return (
    <div className={styles.project}>
      <Row
        target={target}
        references={references}
        depth={0}
        top
        meta={
          <>
            {!open && touched.length > 0 && <Dot />}
            {!project.editable && t("common.readOnly")}
          </>
        }
      >
        <Toggle open={open} onToggle={() => onToggle(target.item, !open)} icon={<Icon name={project.closed ? "lock" : source.icon} size={15} />} name={project.name} />
      </Row>
      {open && <ProjectFiles {...props} />}
    </div>
  );
}

function Tree({ source, references, used, touched, actsAs }: DirectoryProps) {
  const [first] = useState(() => used.slice(0, USED));
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const recent = useQuery({
    queryKey: sourceKey(source, "projects", actsAs, first),
    queryFn: ({ signal }) => source.projects({ ids: first, actsAs, signal }),
    enabled: first.length > 0,
  });
  const all = useInfiniteQuery({
    queryKey: sourceKey(source, "projects", actsAs),
    queryFn: ({ pageParam, signal }) => source.projects({ offset: pageParam, actsAs, signal }),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const got = pages.reduce((sum, p) => sum + p.items.length, 0);
      return last.items.length > 0 && got < last.total ? got : undefined;
    },
  });
  const failed = [recent, all].find((q) => q.isLoadingError);
  if (failed) return <ErrorBox error={failed.error} onRetry={() => void failed.refetch()} />;
  if (recent.isLoading || !all.data) return <Spin className={styles.loading} />;

  const top = first.flatMap((id) => recent.data?.items.find((p) => p.id === id) ?? []);
  const projects = [...top, ...all.data.pages.flatMap((p) => p.items).filter((p) => !first.includes(p.id))];
  if (!projects.length) return <EmptyState>{t("reference.noProjects", { source: source.name })}</EmptyState>;
  return (
    <>
      {projects.map((project) => (
        <ProjectNode
          key={project.id}
          source={source}
          references={references}
          project={project}
          touched={touched.filter((x) => x.project === project.id && x.file.change !== "deleted")}
          first={projects.length === 1 || first.includes(project.id)}
          isOpen={(item, otherwise) => toggled[item] ?? otherwise}
          onToggle={(item, open) => setToggled((was) => ({ ...was, [item]: open }))}
        />
      ))}
      <LoadMore query={all} />
    </>
  );
}

function Hits({ source, references, actsAs, text }: DirectoryProps & { text: string }) {
  const pageLink = usePageLink();
  const found = useInfiniteQuery({
    queryKey: sourceKey(source, "search", actsAs, text),
    queryFn: ({ pageParam, signal }) => source.search({ text, offset: pageParam, actsAs, signal }),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const got = pages.reduce((sum, p) => sum + p.files.length, 0);
      return last.files.length > 0 && got < last.total ? got : undefined;
    },
    placeholderData: keepPreviousData,
  });
  if (found.isLoadingError) return <ErrorBox error={found.error} onRetry={() => void found.refetch()} />;
  if (!found.data) return <Spin className={styles.loading} />;
  const projects = found.data.pages[0]?.projects ?? [];
  const files = found.data.pages.flatMap((p) => p.files);
  const indexing = found.data.pages.at(-1)?.indexing;
  if (!projects.length && !files.length) return <EmptyState>{indexing ? t("reference.building") : t("reference.noFiles")}</EmptyState>;
  return (
    <>
      {indexing && <div className={styles.nothing}>{t("reference.partial")}</div>}
      {projects.map((p) => (
        <Row key={p.id} target={source.refOf(p)} references={references} depth={0} meta={!p.editable && t("common.readOnly")}>
          <a className={styles.what} {...pageLink(source.link(p.id))}>
            <Icon name={source.icon} size={15} />
            <span className={styles.cut}>
              <Highlight text={p.name} q={text} />
            </span>
            <span className={styles.faint}>{t("common.project")}</span>
          </a>
        </Row>
      ))}
      {files.map(({ project, path, kind, snippet }) => (
        <Row key={`${project.id}/${path}`} target={source.refOf(project, path)} references={references} depth={0}>
          <a className={styles.hit} {...pageLink(source.link(project.id, path))} title={path}>
            <span className={styles.what}>
              <FileIcon kind={kind} path={path} size={15} />
              <span className={styles.cut}>
                <Highlight text={baseOf(path)} q={text} />
              </span>
              <span className={`${styles.faint} ${styles.cut}`}>{[project.name, folderOf(path)].filter(Boolean).join(" / ")}</span>
            </span>
            {snippet && (
              <span className={styles.snippet}>
                <Highlight text={snippet} q={text} />
              </span>
            )}
          </a>
        </Row>
      ))}
      <LoadMore query={found} />
    </>
  );
}

export function Directory(props: DirectoryProps) {
  const [typed, setTyped] = useState("");
  const text = useDebounced(typed.trim(), 250);
  return (
    <>
      <div className={styles.search}>
        <SearchInput value={typed} onChange={setTyped} width="100%" placeholder={t("reference.searchAll")} aria-label={t("reference.searchAll")} />
      </div>
      {text && <Hits {...props} text={text} />}
      <div hidden={text !== ""}>
        <Tree {...props} />
      </div>
    </>
  );
}
