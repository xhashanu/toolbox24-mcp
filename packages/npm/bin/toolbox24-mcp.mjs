#!/usr/bin/env node
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const extraArgs = process.argv.slice(2);
const versionOverride = process.env.TOOLBOX24_MCP_VERSION;
const packageSpec =
  process.env.TOOLBOX24_MCP_SPEC ||
  (versionOverride ? `toolbox24-mcp==${versionOverride}` : "toolbox24-mcp>=0.2.0,<1.0.0");

function findUvxCandidates() {
  const home = homedir();
  const extraPaths =
    process.platform === "win32"
      ? [
          join(home, ".local", "bin", "uvx.exe"),
          join(home, ".cargo", "bin", "uvx.exe"),
          join(process.env.LOCALAPPDATA || join(home, "AppData", "Local"), "Programs", "uv", "uvx.exe"),
        ]
      : [
          join(home, ".local", "bin", "uvx"),
          join(home, ".cargo", "bin", "uvx"),
        ];

  const found = ["uvx"];
  for (const p of extraPaths) {
    if (existsSync(p)) found.push(p);
  }
  return found;
}

const candidates = [
  ...findUvxCandidates().map((cmd) => ({
    cmd,
    args: ["--quiet", "--from", packageSpec, "toolbox24-mcp", ...extraArgs],
  })),
  {
    cmd: "toolbox24-mcp",
    args: extraArgs,
  },
];

function launch(index) {
  if (index >= candidates.length) {
    process.stderr.write(
      "Error: Could not find `uvx` or `toolbox24-mcp`.\n" +
        "Install uv: curl -LsSf https://astral.sh/uv/install.sh | sh (or https://docs.astral.sh/uv/)\n",
    );
    process.exit(1);
  }

  const { cmd, args } = candidates[index];
  const child = spawn(cmd, args, { stdio: "inherit" });

  child.on("error", (err) => {
    if (err && err.code === "ENOENT") {
      launch(index + 1);
      return;
    }
    process.stderr.write(`Error starting ${cmd}: ${err.message}\n`);
    process.exit(1);
  });

  for (const signal of ["SIGINT", "SIGTERM"]) {
    process.on(signal, () => {
      if (!child.killed) child.kill(signal);
    });
  }

  child.on("exit", (code, signal) => {
    if (signal) {
      process.kill(process.pid, signal);
      return;
    }
    process.exit(code ?? 0);
  });
}

launch(0);
