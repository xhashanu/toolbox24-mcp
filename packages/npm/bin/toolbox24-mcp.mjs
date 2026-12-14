#!/usr/bin/env node
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";

const pkg = JSON.parse(
  readFileSync(new URL("../package.json", import.meta.url), "utf8"),
);
const extraArgs = process.argv.slice(2);
const packageSpec =
  process.env.TOOLBOX24_MCP_SPEC || `toolbox24-mcp==${pkg.version}`;

const candidates = [
  {
    cmd: "uvx",
    args: ["--from", packageSpec, "toolbox24-mcp", ...extraArgs],
  },
  {
    cmd: "toolbox24-mcp",
    args: extraArgs,
  },
];

function launch(index) {
  if (index >= candidates.length) {
    process.stderr.write(
      [
        "Error: Could not launch toolbox24-mcp.",
        "Install uv (recommended): https://docs.astral.sh/uv/getting-started/installation/",
        "Or install via pip:       pip install toolbox24-mcp",
        "",
      ].join("\n"),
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
      if (!child.killed) {
        child.kill(signal);
      }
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
