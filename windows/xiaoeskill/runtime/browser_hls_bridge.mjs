import { spawn } from "node:child_process";
import { existsSync, lstatSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const INSTALLED_DOWNLOADER = path.join(path.dirname(fileURLToPath(import.meta.url)), "authorized_hls_acquire.py");

function isLinkOrReparsePoint(info) {
  return info?.isSymbolicLink?.() === true ||
    (process.platform === "win32" && info?.isReparsePoint === true);
}

function assertNoSymlinkedPath(value, label) {
  const candidate = path.resolve(value);
  let current = candidate;
  while (true) {
    let info = null;
    try {
      info = lstatSync(current);
    } catch (error) {
      if (error?.code !== "ENOENT") {
        throw new Error(`${label} path could not be inspected`);
      }
    }
    if (isLinkOrReparsePoint(info)) {
      throw new Error(`${label} path is symlinked or unsafe`);
    }
    const parent = path.dirname(current);
    if (parent === current) break;
    current = parent;
  }
  return candidate;
}

function dataRoot() {
  if (process.env.XIAOESKILL_DATA_DIR) {
    return assertNoSymlinkedPath(process.env.XIAOESKILL_DATA_DIR, "configured data root");
  }
  if (process.platform === "win32") {
    return path.join(process.env.LOCALAPPDATA || homedir(), "xiaoeskill");
  }
  return path.join(homedir(), ".local", "share", "xiaoeskill");
}

function jobsRoot() {
  const data = dataRoot();
  if (process.env.XIAOESKILL_JOBS_DIR) {
    return assertNoSymlinkedPath(process.env.XIAOESKILL_JOBS_DIR, "configured jobs root");
  }
  return path.join(data, "jobs");
}

function assertSafeJobDir(jobDir) {
  const root = jobsRoot();
  const resolved = assertNoSymlinkedPath(jobDir, "job directory");
  if (resolved !== root && !resolved.startsWith(`${root}${path.sep}`)) {
    throw new Error("job directory is outside the xiaoeskill jobs root");
  }
  if (!existsSync(resolved) || !lstatSync(resolved).isDirectory()) {
    throw new Error("job directory is unavailable or unsafe");
  }
  return resolved;
}

export function resolvePythonLaunch({
  configured = process.env.XIAOESKILL_PYTHON,
  platform = process.platform,
} = {}) {
  if (typeof configured === "string" && configured.length > 0) {
    return { executable: configured, args: [] };
  }
  if (platform === "win32") {
    return { executable: "py", args: ["-3"] };
  }
  return { executable: "python3", args: [] };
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
  python,
  workers = 8,
}) {
  const safeJobDir = assertSafeJobDir(jobDir);
  const asset = selectHlsAsset(inventory);
  const launch = resolvePythonLaunch({ configured: python });
  const events = [];
  let cursor = 0;
  let exitCode = null;
  let finished = false;
  const child = spawn(
    launch.executable,
    [...launch.args, scriptPath, "--job-dir", safeJobDir, "--workers", String(workers)],
    { stdio: ["pipe", "pipe", "pipe"], shell: false },
  );
  collectLines(child.stdout, (event) => events.push(event));
  collectLines(child.stderr, (event) => events.push(event));
  const completion = new Promise((resolve) => {
    let settled = false;
    const finish = (result) => {
      if (settled) return;
      settled = true;
      finished = true;
      exitCode = result.exitCode;
      resolve(result);
    };
    child.once("error", () => {
      events.push({ event: "error", code: "python_launcher_unavailable" });
      finish({
        exitCode: null,
        success: false,
        errorCode: "python_launcher_unavailable",
        secretMaterialReturned: false,
      });
    });
    child.once("close", (code) => {
      finish({ exitCode: code, success: code === 0, secretMaterialReturned: false });
    });
  });
  child.stdin.on("error", () => {});
  child.stdin.end(JSON.stringify({ url: asset.url, referer }) + "\n");

  return {
    poll() {
      const next = events.slice(cursor);
      cursor = events.length;
      return {
        running: !finished,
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
