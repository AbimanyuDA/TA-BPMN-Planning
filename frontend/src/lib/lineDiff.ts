export interface DiffLine {
  kind: "same" | "added" | "removed";
  text: string;
}

// Past this many line pairs the table would cost more than the diff is worth (sketches are capped
// at 12 000 characters, so this only guards against odd input).
const MAX_CELLS = 4_000_000;

/** A line diff by longest common subsequence: lines kept, removed and added, in reading order. */
export function lineDiff(before: string, after: string): DiffLine[] {
  const a = before === "" ? [] : before.split("\n");
  const b = after === "" ? [] : after.split("\n");
  if (a.length * b.length > MAX_CELLS) {
    return [...a.map((text) => line("removed", text)), ...b.map((text) => line("added", text))];
  }
  // common[i][j]: length of the longest common subsequence of a[i..] and b[j..].
  const common = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      common[i][j] = a[i] === b[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1]);
    }
  }
  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      out.push(line("same", a[i++]));
      j++;
    } else if (common[i + 1][j] >= common[i][j + 1]) {
      out.push(line("removed", a[i++]));
    } else {
      out.push(line("added", b[j++]));
    }
  }
  while (i < a.length) out.push(line("removed", a[i++]));
  while (j < b.length) out.push(line("added", b[j++]));
  return out;
}

function line(kind: DiffLine["kind"], text: string): DiffLine {
  return { kind, text };
}
