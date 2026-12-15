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
      : "toolbox24-mcp>=0.4.22,<1.0.0");

// Detect whether we are running interactive CLI subcommands/flags vs stdio MCP JSON-RPC mode
const _CLI_SUBCOMMANDS = new Set(["setup", "status", "enable", "disable", "--version", "-V", "--help", "-h"]);
const isStdioMcpMode =
  !extraArgs.some((a) => _CLI_SUBCOMMANDS.has(a)) &&
  !(extraArgs.includes("--transport") && extraArgs.includes("http"));

function findBinCandidates(name) {
  const home = homedir();
  const isWin = process.platform === "win32";
  const binName = isWin ? `${name}.exe` : name;
  const localAppData = process.env.LOCALAPPDATA || join(home, "AppData", "Local");
  const extraPaths = isWin
    ? [
        join(home, ".local", "bin", binName),
        join(home, ".cargo", "bin", binName),
        join(localAppData, "Programs", "uv", binName),
        join(localAppData, "Microsoft", "WinGet", "Links", binName),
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
    isPythonFallback: true,
  },
  ...(process.platform === "win32"
    ? []
    : [{ cmd: "python", args: ["-m", "toolbox24_mcp", ...extraArgs], isPythonFallback: true }]),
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

  const candidate = candidates[index];
  const { cmd, args, isPythonFallback } = candidate;
  const child = spawn(cmd, args, {
    stdio: isStdioMcpMode ? ["inherit", "pipe", "inherit"] : "inherit",
    windowsHide: true,
    env: {
      ...process.env,
      UV_NO_PROGRESS: "1",
    },
  });
  activeChild = child;

  // Line-buffered UTF-8 JSON-RPC stdout frame guard in stdio MCP mode
  if (isStdioMcpMode && child.stdout) {
    let stdoutBuf = "";
    child.stdout.setEncoding("utf8");
    child.stdout.on("data", (chunk) => {
      stdoutBuf += chunk;
      let nlIdx;
      while ((nlIdx = stdoutBuf.indexOf("\n")) !== -1) {
        const line = stdoutBuf.slice(0, nlIdx);
        stdoutBuf = stdoutBuf.slice(nlIdx + 1);
        const trimmed = line.trim();
        if (!trimmed) {
          continue;
        }
        if (trimmed.startsWith("{") && trimmed.includes('"jsonrpc"')) {
          process.stdout.write(`${line}\n`);
        } else {
          process.stderr.write(`${line}\n`);
        }
      }
    });
    child.stdout.on("end", () => {
      const trimmed = stdoutBuf.trim();
      if (trimmed) {
        if (trimmed.startsWith("{") && trimmed.includes('"jsonrpc"')) {
          process.stdout.write(`${stdoutBuf}\n`);
        } else {
          process.stderr.write(`${stdoutBuf}\n`);
        }
      }
      stdoutBuf = "";
    });
  }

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
    // On Windows, Microsoft Store python.exe AppExecutionAlias exits with code 9009 instead of ENOENT
    if (process.platform === "win32" && isPythonFallback && code === 9009) {
      launch(index + 1);
      return;
    }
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
