#!/usr/bin/env node
// 骨架护栏：确认「pi 骨架没被你改过」，并且「你写的东西都在扩展层」。
//
//   # 1) 第一次：给干净的 pi 核心拍指纹
//   node verify-skeleton.mjs --pi-core C:/path/to/node_modules/@earendil-works/pi-coding-agent \
//                            --baseline pi-core.sha256.json --record
//
//   # 2) 每次 build / 提交前：比对指纹 + 检查工作区边界
//   node verify-skeleton.mjs --pi-core C:/path/to/node_modules/@earendil-works/pi-coding-agent \
//                            --baseline pi-core.sha256.json --workspace .
//
//   # 3) 交 hosted_agent 前：额外校验 guest ABI 清单
//   node verify-skeleton.mjs ... --abi /etc/agent-compose/guest-abi.json
//
// 退出码 0 = 全过；1 = 有违规。

import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync, existsSync, readdirSync, statSync } from 'node:fs';
import { join, relative, sep, basename } from 'node:path';

const argv = process.argv.slice(2);
const arg = (name, def) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : def;
};
const flag = (name) => argv.includes(`--${name}`);

const PI_CORE = arg('pi-core', null);
const BASELINE = arg('baseline', 'pi-core.sha256.json');
const WORKSPACE = arg('workspace', process.cwd());
const ABI = arg('abi', null);
const EXPECT_PI = arg('expect-pi', '1.6.1');
const RECORD = flag('record');

const problems = [];
const notes = [];
const ok = (m) => notes.push(`  PASS  ${m}`);
const bad = (m) => problems.push(m);

// ---------- 1. 版本锁 ----------
let piVersion = null;
if (PI_CORE) {
  const pj = join(PI_CORE, 'package.json');
  if (!existsSync(pj)) {
    bad(`找不到 pi 核心包：${pj}`);
  } else {
    const pkg = JSON.parse(readFileSync(pj, 'utf8'));
    piVersion = pkg.version;
    if (pkg.name !== '@earendil-works/pi-coding-agent') {
      bad(`--pi-core 指向的不是 pi 核心包（name=${pkg.name}）`);
    } else if (piVersion !== EXPECT_PI) {
      bad(`pi 版本 ${piVersion} != 平台基线 ${EXPECT_PI}（比赛用的是 1.6.1，不要用 latest）`);
    } else {
      ok(`pi 版本锁定 ${piVersion}`);
    }
  }
} else {
  notes.push('  SKIP  未传 --pi-core，跳过版本与核心指纹校验');
}

// ---------- 2. 核心指纹（证明骨架未被修改） ----------
// 注意：不要跳过 dist —— npm 包的 bin 就是 dist/bundle/cli.js，那正是骨架本体。
const SKIP_DIRS = new Set(['node_modules', '.git', 'coverage']);
function walk(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!SKIP_DIRS.has(entry.name)) walk(p, out);
    } else if (entry.isFile()) out.push(p);
  }
  return out;
}
const sha = (file) => createHash('sha256').update(readFileSync(file)).digest('hex');

if (PI_CORE && existsSync(PI_CORE)) {
  const files = walk(PI_CORE)
    .map((f) => [relative(PI_CORE, f).split(sep).join('/'), sha(f)])
    .sort(([a], [b]) => (a < b ? -1 : 1));
  const digest = createHash('sha256').update(JSON.stringify(files)).digest('hex');

  if (RECORD) {
    writeFileSync(BASELINE, JSON.stringify({ piVersion, digest, files }, null, 2), 'utf8');
    ok(`已记录核心指纹 ${digest.slice(0, 16)}…（${files.length} 个文件）→ ${BASELINE}`);
  } else if (!existsSync(BASELINE)) {
    bad(`缺少基线指纹 ${BASELINE}，先跑一次 --record`);
  } else {
    const base = JSON.parse(readFileSync(BASELINE, 'utf8'));
    if (base.digest === digest) {
      ok(`核心指纹一致 ${digest.slice(0, 16)}…（骨架零改动）`);
    } else {
      const before = new Map(base.files);
      const after = new Map(files);
      const added = [...after.keys()].filter((k) => !before.has(k));
      const removed = [...before.keys()].filter((k) => !after.has(k));
      const changed = [...after.keys()].filter((k) => before.has(k) && before.get(k) !== after.get(k));
      bad(`核心指纹变了：新增 ${added.length} / 删除 ${removed.length} / 修改 ${changed.length}`);
      for (const f of [...added.map((f) => `+ ${f}`), ...removed.map((f) => `- ${f}`), ...changed.map((f) => `~ ${f}`)].slice(0, 25)) {
        problems.push(`         ${f}`);
      }
    }
  }
}

// ---------- 3. 工作区边界（你只能碰扩展层） ----------
const ALLOWED_EXACT = new Set([
  'agents.md', 'system.md', 'settings.json', 'models.json', 'package.json',
  'package-lock.json', 'dockerfile', '.dockerignore', 'readme.md',
]);
const ALLOWED_PREFIX = ['.pi/', '.agents/', 'skills/', 'prompts/', 'agent/', 'scripts/', 'assets/', 'references/'];

if (existsSync(WORKSPACE)) {
  const files = walk(WORKSPACE).map((f) => relative(WORKSPACE, f).split(sep).join('/'));
  const offenders = [];
  for (const f of files) {
    const lower = f.toLowerCase();
    if (ALLOWED_EXACT.has(lower) || ALLOWED_PREFIX.some((p) => lower.startsWith(p))) continue;
    if (lower.endsWith('.md') && !lower.includes('/')) continue;
    offenders.push(f);
  }
  // 内嵌核心 = 改骨架的前兆（walk 会跳过 node_modules，所以这里要显式点检）
  const VENDOR_SHAPES = [
    'node_modules/@earendil-works/pi-coding-agent',
    'node_modules/@earendil-works',
    'pi-coding-agent',
    'dist/bundle/cli.js',
  ];
  for (const shape of VENDOR_SHAPES) {
    if (existsSync(join(WORKSPACE, shape))) bad(`工作区里出现了核心副本：${shape}（骨架应当来自只读安装，不要 vendoring）`);
  }
  const vendored = files.filter((f) => f.includes('node_modules/@earendil-works/') || f.includes('pi-coding-agent/dist/') || f.endsWith('dist/bundle/cli.js'));
  for (const v of vendored) bad(`工作区里出现了核心副本：${v}`);

  if (offenders.length === 0) {
    ok(`工作区 ${files.length} 个文件全部落在扩展层路径内`);
  } else {
    bad(`工作区有 ${offenders.length} 个文件不在扩展层路径内：`);
    for (const o of offenders.slice(0, 25)) problems.push(`         ${o}`);
    problems.push('         允许的位置：AGENTS.md / SYSTEM.md / settings.json / models.json / .pi/** / .agents/** / skills/** / prompts/**');
  }
}

// ---------- 4. guest ABI 自证（交镜像前跑） ----------
if (ABI) {
  if (!existsSync(ABI)) {
    bad(`找不到 ABI 清单 ${ABI}`);
  } else {
    try {
      const abi = JSON.parse(readFileSync(ABI, 'utf8'));
      const providers = Object.keys(abi.providers || {});
      if (!abi.guestAbi) bad('guestAbi = 0：manifest 缺失或损坏，平台会当成 legacy guest');
      else ok(`guestAbi = ${abi.guestAbi}`);
      if (!providers.includes('pi')) bad(`providers 里没有 pi（当前：${providers.join(', ') || '空'}）`);
      else ok(`providers 含 pi（${providers.join(', ')}）`);
      if (abi.runtimeVersion) ok(`runtimeVersion = ${abi.runtimeVersion}`);
    } catch (e) {
      bad(`ABI 清单不是合法 JSON：${e.message}`);
    }
  }
}

// ---------- 汇总 ----------
console.log('\n=== 骨架护栏 ===');
for (const n of notes) console.log(n);
if (problems.length) {
  console.log('\n=== 违规 ===');
  for (const p of problems) console.log(`  FAIL  ${p}`);
  console.log(`\n结论：不通过（${problems.length} 项）`);
  process.exit(1);
}
console.log('\n结论：通过 —— 骨架未改动，你的产出都在扩展层');
