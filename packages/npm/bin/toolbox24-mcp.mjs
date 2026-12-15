#!/usr/bin/env node
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const extraArgs = process.argv.slice(2);

function readPackageVersion() {
  try {
    const pkgPath = new URL("../package.json", import.meta.url);
    const pkg = JSON.parse(readFileSync(pkgPath, "utf8"));
    if (pkg && typeof pkg.version === "string" && pkg.version.trim()) {
      return pkg.version.trim();
    }
  } catch {
    // Fall back below if package.json is unreadable
  }
  return null;
}

const pkgVersion = readPackageVersion();
const versionOverride = process.env.TOOLBOX24_MCP_VERSION?.trim();
const packageSpec =
  process.env.TOOLBOX24_MCP_SPEC?.trim() ||
  (versionOverride
    ? `toolbox24-mcp==${versionOverride}`
    : pkgVersion
      ? `toolbox24-mcp==${pkgVersion}`
      : "toolbox24-mcp>=0.2.0,<1.0.0");

function findBinCandidates(name) {
  const home = homedir();
  const isWin = process.platform === "win32";
  const binName = isWin ? `${name}.exe` : name;
  const extraPaths = isWin
    ? [
        join(home, ".local", "bin", binName),
        join(home, ".cargo", "bin", binName),
        join(process.env.LOCALAPPDATA || join(home, "AppData", "Local"), "Programs", "uv", binName),
      ]
    : [
        join(home, ".local", "bin", binName),
        join(home, ".cargo", "bin", binName),
        join("/usr/local/bin", binName),
        join("/opt/homebrew/bin", binName),
      ];

  const seen = new Set([name]);
  const found = [name];
  for (const p of extraPaths) {
    if (!seen.has(p) && existsSync(p)) {
      seen.add(p);
      found.push(p);
    }
  }
  return found;
}

const candidates = [
  ...findBinCandidates("uvx").map((cmd) => ({
    cmd,
    args: ["--quiet", "--from", packageSpec, "toolbox24-mcp", ...extraArgs],
  })),
  ...findBinCandidates("uv").map((cmd) => ({
    cmd,
    args: ["tool", "run", "--quiet", "--from", packageSpec, "toolbox24-mcp", ...extraArgs],
  })),
  {
    cmd: "pipx",
    args: ["run", "--quiet", "--spec", packageSpec, "toolbox24-mcp", ...extraArgs],
  },
  {
    cmd: "toolbox24-mcp",
    args: extraArgs,
  },
  {
    cmd: process.platform === "win32" ? "python" : "python3",
    args: ["-m", "toolbox24_mcp", ...extraArgs],
  },
  ...(process.platform === "win32"
    ? []
    : [{ cmd: "python", args: ["-m", "toolbox24_mcp", ...extraArgs] }]),
];

let activeChild = null;
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    if (activeChild && !activeChild.killed) {
      activeChild.kill(signal);
    }
  });
}

function launch(index) {
  if (index >= candidates.length) {
    process.stderr.write(
      "Error: Could not find `uvx`, `uv`, `pipx`, or `toolbox24-mcp` on PATH.\n" +
        "Install uv (recommended):\n" +
        "  macOS/Linux: curl -LsSf https://astral.sh/uv/install.sh | sh\n" +
        "  Windows:     powershell -ExecutionPolicy ByPass -c \"irm https://astral.sh/uv/install.ps1 | iex\"\n" +
        "Or install directly with pip: pip install toolbox24-mcp\n",
    );
    process.exit(1);
  }

  const { cmd, args } = candidates[index];
  const child = spawn(cmd, args, {
    stdio: "inherit",
    windowsHide: true,
    env: {
      ...process.env,
      UV_NO_PROGRESS: "1",
    },
  });
  activeChild = child;

  child.on("error", (err) => {
    if (err && err.code === "ENOENT") {
      activeChild = null;
      launch(index + 1);
      return;
    }
    process.stderr.write(`Error starting ${cmd}: ${err.message}\n`);
    process.exit(1);
  });

  child.on("exit", (code, signal) => {
    activeChild = null;
    if (signal) {
      if (process.platform === "win32") {
        process.exit(1);
      }
      process.kill(process.pid, signal);
      return;
    }
    process.exit(code ?? 0);
  });
}

launch(0);
