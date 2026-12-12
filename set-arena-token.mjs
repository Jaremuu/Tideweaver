#!/usr/bin/env node
// Store the Cyber Arena bearer token in the DSH local credential store.
//
//   node set-arena-token.mjs <TOKEN>
//   node set-arena-token.mjs <TOKEN> --dry-run
//   node set-arena-token.mjs <TOKEN> --path C:\path\to\.credentials.yaml
//
// The value lands in the `refs:` section of ~/.dsh/.credentials.yaml. That store
// is watched, so the `cyber-arena` MCP connection (which resolves
// ${credential:ARENA_TOKEN} with expandTemplates) reconnects on its own and
// exposes mcp__cyber-arena__* tools without restarting dsh. The token never
// enters the plugin bundle or its configuration.

import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

const args = process.argv.slice(2);
const token = args.find((a) => !a.startsWith('--'));
const dryRun = args.includes('--dry-run');
const pathFlag = args.indexOf('--path');
const storePath =
  pathFlag >= 0 && args[pathFlag + 1]
    ? args[pathFlag + 1]
    : join(process.env.USERPROFILE || homedir(), '.dsh', '.credentials.yaml');

if (!token) {
  console.error('usage: node set-arena-token.mjs <TOKEN> [--dry-run] [--path FILE]');
  process.exit(2);
}
if (/[\r\n]/.test(token)) {
  console.error('token must be a single line');
  process.exit(2);
}
if (!existsSync(storePath)) {
  console.error(`credential store not found: ${storePath}`);
  process.exit(2);
}

const raw = readFileSync(storePath, 'utf8');
const eol = raw.includes('\r\n') ? '\r\n' : '\n'; // 保持原文件的换行风格，别把 LF 文件整体改成 CRLF
const lines = raw.split(/\r?\n/);

const refsIndex = lines.findIndex((l) => /^refs:\s*$/.test(l));
if (refsIndex < 0) {
  console.error('no top-level `refs:` section in the credential store');
  process.exit(2);
}

// Walk the indented block that belongs to `refs:`.
let end = refsIndex + 1;
while (end < lines.length) {
  const line = lines[end];
  if (/^\s+\S/.test(line)) {
    end += 1;
    continue;
  }
  if (line.trim() === '' && end + 1 < lines.length && /^\s+\S/.test(lines[end + 1])) {
    end += 1;
    continue;
  }
  break;
}

const kept = lines
  .slice(refsIndex + 1, end)
  .filter((l) => l.trim() !== '' && !/^\s+ARENA_TOKEN\s*:/.test(l));
const block = [`  ARENA_TOKEN: ${token}`, ...kept];
const result = [...lines.slice(0, refsIndex + 1), ...block, ...lines.slice(end)];

console.log('--- refs: section after write ---');
for (const line of result.slice(refsIndex, refsIndex + block.length + 1)) {
  // 脱敏所有值，不只是 ARENA_TOKEN：回显别的 ref（例如模型 key）等于把密钥打到终端
  console.log(line.replace(/^(\s+[\w.-]+:\s*).+$/, '$1<redacted>'));
}

if (dryRun) {
  console.log('--- dry run, nothing written ---');
  process.exit(0);
}

writeFileSync(storePath, result.join(eol), 'utf8');
console.log(`written: ${storePath}`);
console.log('cyber-arena reconnects automatically; tools register as mcp__cyber-arena__*');
