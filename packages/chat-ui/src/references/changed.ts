import type { Change, ChangedFile, Changes } from "./source";

export interface Touched {
  project: string;
  commit: string;
  file: ChangedFile;
}

function inEffect({ changes }: Changes): Change[] {
  const made = new Set(changes.map((c) => c.commit));
  return changes.filter((c) => !c.undone_by && !(c.reverts && made.has(c.reverts)));
}

export function touchedFiles(changes: Changes | undefined): Touched[] {
  const last = new Map<string, Touched>();
  for (const { project_id: project, commit, files } of changes ? inEffect(changes) : [])
    for (const file of files) {
      if (file.old_path) last.delete(`${project}/${file.old_path}`);
      last.set(`${project}/${file.path}`, { project, commit, file });
    }
  return [...last.values()];
}
