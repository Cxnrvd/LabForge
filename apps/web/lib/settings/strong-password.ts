/**
 * Random passwords for the "generate a strong password for each new node" setting.
 * The alphabet leaves out look-alike characters and everything the schema's password rule refuses
 * (" ' ` $ ; \ and newlines), so a generated value always passes validation and is safe to paste
 * into a shell or a Compose env file.
 */

const LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
const DIGITS = "23456789";
const SYMBOLS = "-_.!@#%^*+=";

function pick(set: string, rnd: (max: number) => number): string {
  return set[rnd(set.length)]!;
}

/** Uniform random integer below `max` from the platform CSPRNG, without modulo bias. */
function secureInt(max: number): number {
  const limit = Math.floor(0x1_0000_0000 / max) * max;
  const buf = new Uint32Array(1);
  do {
    crypto.getRandomValues(buf);
  } while (buf[0]! >= limit);
  return buf[0]! % max;
}

/** 16 characters by default: at least one letter, one digit and one symbol, then shuffled. */
export function generateStrongPassword(
  length = 16,
  rnd: (max: number) => number = secureInt,
): string {
  const all = LETTERS + DIGITS + SYMBOLS;
  const chars = [pick(LETTERS, rnd), pick(DIGITS, rnd), pick(SYMBOLS, rnd)];
  while (chars.length < length) chars.push(pick(all, rnd));
  for (let i = chars.length - 1; i > 0; i -= 1) {
    const j = rnd(i + 1);
    [chars[i], chars[j]] = [chars[j]!, chars[i]!];
  }
  return chars.join("");
}
