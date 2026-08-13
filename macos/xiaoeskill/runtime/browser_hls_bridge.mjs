import { spawn } from "node:child_process";
import { existsSync, lstatSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const INSTALLED_DOWNLOADER = path.join(path.dirname(fileURLToPath(import.meta.url)), "authorized_hls_acquire.py");

function dataRoot() {
  if (process.env.XIAOESKILL_DATA_DIR) return path.resolve(process.env.XIAOESKILL_DATA_DIR);
  if (process.platform === "win32") {
    return path.join(process.env.LOCALAPPDATA || homedir(), "xiaoeskill");
  }
  return path.join(homedir(), ".local", "share", "xiaoeskill");
}

function jobsRoot() {
  return path.resolve(process.env.XIAOESKILL_JOBS_DIR || path.join(dataRoot(), "jobs"));
}

function assertSafeJobDir(jobDir) {
  const root = jobsRoot();
  const resolved = path.resolve(jobDir);
  if (resolved !== root && !resolved.startsWith(`${root}${path.sep}`)) {
    throw new Error("job directory is outside the xiaoeskill jobs root");
  }
  if (!existsSync(resolved) || !lstatSync(resolved).isDirectory() || lstatSync(resolved).isSymbolicLink()) {
    throw new Error("job directory is unavailable or unsafe");
  }
  return resolved;
}

function selectHlsAsset(inventory) {
  const assets = Array.isArray(inventory?.assets) ? inventory.assets : [];
  const candidates = assets.filter((asset) => {
    if (typeof asset?.url !== "string") return false;
    try {
      return new URL(asset.url).pathname.toLowerCase().endsWith(".m3u8");
    } catch {
      return false;
    }
  });
  if (candidates.length !== 1) {
    throw new Error(`expected exactly one observed HLS manifest, found ${candidates.length}`);
  }
  return candidates[0];
}

function parseLine(line) {
  try {
    const value = JSON.parse(line);
    if (value && typeof value === "object" && typeof value.event === "string") {
      return value;
    }
  } catch {
    return { event: "runtime_output_redacted" };
  }
  return { event: "runtime_output_redacted" };
}

function collectLines(stream, onLine) {
  let buffered = "";
  stream.setEncoding("utf8");
  stream.on("data", (chunk) => {
    buffered += chunk;
    while (buffered.includes("\n")) {
      const index = buffered.indexOf("\n");
      const line = buffered.slice(0, index).trim();
      buffered = buffered.slice(index + 1);
      if (line) onLine(parseLine(line));
    }
    if (buffered.length > 65_536) {
      buffered = "";
      onLine({ event: "runtime_output_redacted" });
    }
  });
  stream.on("end", () => {
    const line = buffered.trim();
    if (line) onLine(parseLine(line));
  });
}

export function classifyObservedHls(inventory) {
  const assets = Array.isArray(inventory?.assets) ? inventory.assets : [];
  let hlsManifestCount = 0;
  let transportStreamCount = 0;
  for (const asset of assets) {
    if (typeof asset?.url !== "string") continue;
    let pathname = "";
    try {
      pathname = new URL(asset.url).pathname.toLowerCase();
    } catch {
      continue;
    }
    hlsManifestCount += Number(pathname.endsWith(".m3u8"));
    transportStreamCount += Number(pathname.endsWith(".ts"));
  }
  return {
    inventoryIdPresent: Boolean(inventory?.id),
    hlsManifestCount,
    transportStreamCount,
    secretMaterialReturned: false,
  };
}

export function startAuthorizedHlsAcquire({
  inventory,
  jobDir,
  referer,
  scriptPath = INSTALLED_DOWNLOADER,
  python = process.env.XIAOESKILL_PYTHON || (process.platform === "win32" ? "python" : "python3"),
  workers = 8,
}) {
  const safeJobDir = assertSafeJobDir(jobDir);
  const asset = selectHlsAsset(inventory);
  const events = [];
  let cursor = 0;
  let exitCode = null;
  const child = spawn(
    python,
    [scriptPath, "--job-dir", safeJobDir, "--workers", String(workers)],
    { stdio: ["pipe", "pipe", "pipe"], shell: false },
  );
  collectLines(child.stdout, (event) => events.push(event));
  collectLines(child.stderr, (event) => events.push(event));
  const completion = new Promise((resolve) => {
    child.on("close", (code) => {
      exitCode = code;
      resolve({ exitCode: code, success: code === 0 });
    });
  });
  child.stdin.end(JSON.stringify({ url: asset.url, referer }) + "\n");

  return {
    poll() {
      const next = events.slice(cursor);
      cursor = events.length;
      return {
        running: exitCode === null,
        exitCode,
        events: next,
        secretMaterialReturned: false,
      };
    },
    async wait() {
      const result = await completion;
      return { ...result, secretMaterialReturned: false };
    },
  };
}
