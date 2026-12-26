/**
 * Zero-dependency standard ZIP archive creator (STORE / method 0, UTF-8 names, IEEE CRC-32).
 * Works completely offline in any modern browser or WKWebView and verifies cleanly with Python zipfile.
 */

import { S } from './strings.js';

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) {
      c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    }
    table[i] = c >>> 0;
  }
  return table;
})();

export function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function dosDateTime(date = new Date()) {
  const year = Math.max(1980, date.getUTCFullYear());
  const dosDate = ((year - 1980) << 9) | ((date.getUTCMonth() + 1) << 5) | date.getUTCDate();
  const dosTime = (date.getUTCHours() << 11) | (date.getUTCMinutes() << 5) | (date.getUTCSeconds() >> 1);
  return { dosDate, dosTime };
}

/**
 * Create a valid ZIP Uint8Array from [{name: string, data: Uint8Array | ArrayBuffer | string}].
 */
export function createZip(entries, date = new Date()) {
  const enc = new TextEncoder();
  const { dosDate, dosTime } = dosDateTime(date);
  const prepared = entries.map((entry) => {
    const nameBytes = enc.encode(entry.name);
    let dataBytes;
    if (entry.data instanceof Uint8Array) {
      dataBytes = entry.data;
    } else if (entry.data instanceof ArrayBuffer) {
      dataBytes = new Uint8Array(entry.data);
    } else {
      dataBytes = enc.encode(String(entry.data));
    }
    return {
      nameBytes,
      dataBytes,
      crc: crc32(dataBytes),
      offset: 0,
    };
  });

  let localSize = 0;
  let centralSize = 0;
  for (const item of prepared) {
    item.offset = localSize;
    localSize += 30 + item.nameBytes.length + item.dataBytes.length;
    centralSize += 46 + item.nameBytes.length;
  }

  const totalSize = localSize + centralSize + 22;
  const out = new Uint8Array(totalSize);
  const view = new DataView(out.buffer);
  let pos = 0;

  // Local file headers + file data
  for (const item of prepared) {
    view.setUint32(pos, 0x04034b50, true); // signature
    view.setUint16(pos + 4, 20, true);     // version needed (2.0)
    view.setUint16(pos + 6, 0x0800, true); // general purpose bit 11 (UTF-8)
    view.setUint16(pos + 8, 0, true);      // compression method: STORE
    view.setUint16(pos + 10, dosTime, true);
    view.setUint16(pos + 12, dosDate, true);
    view.setUint32(pos + 14, item.crc, true);
    view.setUint32(pos + 18, item.dataBytes.length, true);
    view.setUint32(pos + 22, item.dataBytes.length, true);
    view.setUint16(pos + 26, item.nameBytes.length, true);
    view.setUint16(pos + 28, 0, true);     // extra field length
    pos += 30;
    out.set(item.nameBytes, pos);
    pos += item.nameBytes.length;
    out.set(item.dataBytes, pos);
    pos += item.dataBytes.length;
  }

  // Central directory
  const centralOffset = pos;
  for (const item of prepared) {
    view.setUint32(pos, 0x02014b50, true); // signature
    view.setUint16(pos + 4, 20, true);     // version made by
    view.setUint16(pos + 6, 20, true);     // version needed
    view.setUint16(pos + 8, 0x0800, true); // UTF-8 flag
    view.setUint16(pos + 10, 0, true);     // STORE
    view.setUint16(pos + 12, dosTime, true);
    view.setUint16(pos + 14, dosDate, true);
    view.setUint32(pos + 16, item.crc, true);
    view.setUint32(pos + 20, item.dataBytes.length, true);
    view.setUint32(pos + 24, item.dataBytes.length, true);
    view.setUint16(pos + 28, item.nameBytes.length, true);
    view.setUint16(pos + 30, 0, true);     // extra len
    view.setUint16(pos + 32, 0, true);     // comment len
    view.setUint16(pos + 34, 0, true);     // disk start
    view.setUint16(pos + 36, 0, true);     // internal attrs
    view.setUint32(pos + 38, 0, true);     // external attrs
    view.setUint32(pos + 42, item.offset, true);
    pos += 46;
    out.set(item.nameBytes, pos);
    pos += item.nameBytes.length;
  }

  // End of central directory record
  view.setUint32(pos, 0x06054b50, true);
  view.setUint16(pos + 4, 0, true);
  view.setUint16(pos + 6, 0, true);
  view.setUint16(pos + 8, prepared.length, true);
  view.setUint16(pos + 10, prepared.length, true);
  view.setUint32(pos + 12, centralSize, true);
  view.setUint32(pos + 16, centralOffset, true);
  view.setUint16(pos + 20, 0, true);

  return out;
}

function safeFilePart(str) {
  return String(str || 'run').replace(/[^a-zA-Z0-9._-]+/g, '_');
}

/**
 * Build the complete export ZIP containing reports, cards, README, and any opened .skr files.
 */
export function buildExportZip({ reports, cards, rawFiles = [], isExample = false }) {
  const readmeLines = [
    S.exportReadme.header,
    '======================',
    '',
    isExample ? S.exportReadme.exampleWarning : S.exportReadme.realNote,
    '',
    'Files included:',
    ...S.exportReadme.contents.map((l) => `  - ${l}`),
    '',
    `${S.day.notMeasuredHeading}:`,
    ...S.day.notMeasuredItems.map((l) => `  - ${l}`),
    '',
  ];

  const entries = [
    { name: 'README.txt', data: readmeLines.join('\n') },
    { name: 'runs.json', data: JSON.stringify(reports, null, 2) + '\n' },
    { name: 'cards.json', data: JSON.stringify(cards, null, 2) + '\n' },
  ];

  reports.forEach((rep, i) => {
    const slug = `${String(i + 1).padStart(2, '0')}-${safeFilePart(rep.run_id)}`;
    entries.push({
      name: `runs/${slug}.report.json`,
      data: JSON.stringify(rep, null, 2) + '\n',
    });
    const card = cards[i];
    if (card) {
      entries.push({
        name: `runs/${slug}.card.json`,
        data: JSON.stringify(card, null, 2) + '\n',
      });
    }
  });

  const used = new Set();
  for (const rf of rawFiles) {
    if (rf && rf.name && rf.bytes) {
      // two different recordings may both be called run1.skr: the second becomes run1-2.skr, and neither is lost when the zip is unpacked
      const plain = safeFilePart(rf.name), dot = plain.lastIndexOf('.') > 0 ? plain.lastIndexOf('.') : plain.length;
      let name = plain;
      for (let n = 2; used.has(name.toLowerCase()); n++) name = `${plain.slice(0, dot)}-${n}${plain.slice(dot)}`;
      used.add(name.toLowerCase());
      entries.push({
        name: `recordings/${name}`,
        data: rf.bytes instanceof Uint8Array ? rf.bytes : new Uint8Array(rf.bytes),
      });
    }
  }

  return {
    bytes: createZip(entries),
    fileCount: entries.length,
    names: entries.map((e) => e.name),
    filename: isExample ? 'ski-example-day.zip' : 'ski-day-export.zip',
  };
}
