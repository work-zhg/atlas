const TOUCHES = /[\w)]/;

export function insertAtCursor(el: HTMLInputElement | HTMLTextAreaElement, text: string): void {
  el.focus();
  const from = el.selectionStart ?? el.value.length;
  const put = TOUCHES.test(el.value.charAt(from - 1)) ? ` ${text}` : text;
  if (document.execCommand("insertText", false, put)) return;
  el.setRangeText(put, from, el.selectionEnd ?? from, "end");
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

export function moveToEnd(el: HTMLInputElement | HTMLTextAreaElement): void {
  el.setSelectionRange(el.value.length, el.value.length);
}
