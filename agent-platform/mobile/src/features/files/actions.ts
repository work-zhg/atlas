import { Directory, File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";

import { t } from "@/i18n";

import { baseName } from "./look";

async function toCache(url: string, path: string): Promise<File> {
  const dir = new Directory(Paths.cache, "files");
  if (!dir.exists) dir.create({ intermediates: true });
  const target = new File(dir, baseName(path) || "file");
  return File.downloadFileAsync(url, target, { idempotent: true });
}

export async function shareFile(url: string, path: string): Promise<void> {
  const file = await toCache(url, path);
  if (!(await Sharing.isAvailableAsync())) throw new Error(t("files.cantShare"));
  await Sharing.shareAsync(file.uri, { dialogTitle: baseName(path) });
}

export async function openWithOtherApp(url: string, path: string): Promise<void> {
  const file = await toCache(url, path);
  if (!(await File.canPreview(file))) throw new Error(t("files.noApp"));
  await File.preview(file);
}

export async function saveToDevice(url: string, path: string, mimeType: string | null = null): Promise<string> {
  const file = await toCache(url, path);
  const dir = await Directory.pickDirectoryAsync();
  const target = dir.createFile(baseName(path), mimeType);
  await target.write(await file.bytes());
  return dir.name;
}
