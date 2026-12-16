import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";

const binPath = fileURLToPath(
  new URL("../bin/toolbox24-mcp.mjs", import.meta.url),
);
const pkg = JSON.parse(
  readFileSync(new URL("../package.json", import.meta.url), "utf8"),
);

test("thin npm wrapper forwards --version and matches package.json version", async () => {
  const output = await new Promise((resolve, reject) => {
    const proc = spawn(process.execPath, [binPath, "--version"], {
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    proc.stdout.setEncoding("utf8");
    proc.stderr.setEncoding("utf8");
    proc.stdout.on("data", (d) => (stdout += d));
    proc.stderr.on("data", (d) => (stderr += d));
    proc.on("error", reject);
    proc.on("exit", (code) => {
      if (code !== 0) {
        reject(new Error(`Exited ${code}: ${stderr}`));
      } else {
        resolve(stdout.trim());
      }
    });
  });

  assert.match(output, /toolbox24-mcp\s+\d+\.\d+\.\d+/);
  assert.ok(
    output.includes(pkg.version),
    `Expected --version output (${output}) to include package.json version (${pkg.version})`,
  );
});

test("thin npm wrapper launches toolbox24-mcp and serves MCP tools over stdio", async () => {
  const proc = spawn(process.execPath, [binPath], {
    stdio: ["pipe", "pipe", "pipe"],
  });

  const messages = [];
  let buffer = "";

  const done = new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      proc.kill();
      reject(new Error("Timed out waiting for MCP responses"));
    }, 20000);

    proc.stdout.setEncoding("utf8");
    proc.stdout.on("data", (chunk) => {
      buffer += chunk;
      let idx;
      while ((idx = buffer.indexOf("\n")) !== -1) {
        const line = buffer.slice(0, idx).trim();
        buffer = buffer.slice(idx + 1);
        if (!line) continue;
        messages.push(JSON.parse(line));
        if (messages.length >= 2) {
          clearTimeout(timer);
          resolve();
        }
      }
    });

    proc.on("error", (err) => {
      clearTimeout(timer);
      reject(err);
    });
  });

  const reqs = [
    {
      jsonrpc: "2.0",
      id: 1,
      method: "initialize",
      params: {
        protocolVersion: "2024-11-05",
        capabilities: {},
        clientInfo: { name: "wrapper-test", version: "1.0" },
      },
    },
    { jsonrpc: "2.0", method: "notifications/initialized" },
    { jsonrpc: "2.0", id: 2, method: "tools/list", params: {} },
  ];

  for (const r of reqs) {
    proc.stdin.write(`${JSON.stringify(r)}\n`);
  }

  await done;
  proc.kill();

  const initResp = messages.find((m) => m.id === 1);
  const listResp = messages.find((m) => m.id === 2);

  assert.equal(initResp.result.serverInfo.name, "toolbox24");
  const toolNames = listResp.result.tools.map((t) => t.name).sort();
  assert.deepEqual(toolNames, [
    "convert_units",
    "execute_tool",
    "get_tool_schema",
    "list_categories",
    "manage_categories",
    "resolve_unit_symbol",
    "search_tools",
    "smart_solve",
  ]);
});
