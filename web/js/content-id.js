/** The same bytes give the same id, whatever the file is called. Two 53-bit hashes and the length: against mix-ups, not against attackers.
 *  (crypto.subtle is not there on the iPhone, because edgehold:// is not a "secure" address.) */
export function contentId(bytes) {
  const one = (seed) => {
    let a = 0xdeadbeef ^ seed, b = 0x41c6ce57 ^ seed;
    for (const x of bytes) { a = Math.imul(a ^ x, 2654435761); b = Math.imul(b ^ x, 1597334677); }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
  };
  return `${bytes.length}-${one(1)}-${one(2)}`;
}
