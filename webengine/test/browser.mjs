// Starts chromium or webkit. A Chromium from another Playwright version is good enough; CHROMIUM=PATH chooses one.
import { existsSync, readdirSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import * as pw from 'playwright';

function chromium() {
  if (process.env.CHROMIUM) return process.env.CHROMIUM;
  if (existsSync(pw.chromium.executablePath())) return undefined;
  const dir = process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), '.cache/ms-playwright');
  const found = existsSync(dir) ? readdirSync(dir).filter(d => /^chromium-\d+$/.test(d)).sort().reverse().map(d => path.join(dir, d, 'chrome-linux64/chrome')).find(existsSync) : undefined;
  return found;
}
export const launch = (kind) => pw[kind].launch(kind === 'chromium' ? { executablePath: chromium() } : {});
