export function takesLatest(held: number | undefined, latest: number, dirty: boolean): boolean {
  return held === undefined || (!dirty && latest > held);
}
