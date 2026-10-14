function fnv1a(text: string, seed: number): string {
  let hash = seed;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

/**
 * A stable fingerprint for cache keys: length plus two FNV-1a hashes with different seeds, so an
 * accidental collision (which would serve a wrong cached diff) is practically impossible.
 * Not for anything security-related.
 */
export function fingerprint(text: string): string {
  return `${text.length}-${fnv1a(text, 0x811c9dc5)}${fnv1a(text, 0x01000193)}`;
}
