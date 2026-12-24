/** 让浏览器把一份内容存成文件（只能在网页里用）。 */
export function saveFile(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  // 马上收回的话，有的浏览器还没开始存
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
