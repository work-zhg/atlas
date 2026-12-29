export const baseOf = (path: string) => path.slice(path.lastIndexOf("/") + 1);
export const folderOf = (path: string) => path.slice(0, Math.max(0, path.lastIndexOf("/")));

export interface Folder<F> {
  path: string;
  name: string;
  folders: Folder<F>[];
  files: F[];
}

export function folderTree<F extends { path: string }>(files: readonly F[]): Folder<F> {
  const root: Folder<F> = { path: "", name: "", folders: [], files: [] };
  const known = new Map([["", root]]);
  const at = (path: string): Folder<F> => {
    const found = known.get(path);
    if (found) return found;
    const made: Folder<F> = { path, name: baseOf(path), folders: [], files: [] };
    known.set(path, made);
    at(folderOf(path)).folders.push(made);
    return made;
  };
  for (const file of files) at(folderOf(file.path)).files.push(file);
  return root;
}
