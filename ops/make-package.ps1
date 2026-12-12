#!/usr/bin/env pwsh
# 打包交接工作区（Windows 侧执行）
#   .\ops\make-package.ps1
# 产出：dist\workspace-handover-YYYYMMDD-HHmm.tar.gz
# 规则：只带代码/文档/脚本；不带 work\（沙盒、含真实 token）、research\、bundles\、node_modules、__pycache__、日志
$ErrorActionPreference = 'Stop'
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

$root = Split-Path -Parent $PSScriptRoot
$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$pkg = Join-Path $dist "workspace-handover-$stamp.tar.gz"

$include = @('agent', 'docs', 'ops', 'contracts', 'harness',
             'set-arena-token.mjs', 'verify-skeleton.mjs')
$missing = $include | Where-Object { -not (Test-Path (Join-Path $root $_)) }
if ($missing) { Write-Host "警告：以下条目不存在，跳过：$($missing -join ', ')" -ForegroundColor Yellow }

# 1) 先做密钥扫描（打包前拒绝）
Write-Host '== 密钥扫描 ==' -ForegroundColor Cyan
$leak = $false
foreach ($item in $include) {
    $p = Join-Path $root $item
    if (-not (Test-Path $p)) { continue }
    $hits = Get-ChildItem $p -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in '.py', '.md', '.json', '.sh', '.ps1', '.mjs', '.yml', '.yaml', '.txt' } |
        Select-String -Pattern 'arena_pat_[A-Za-z0-9_-]{20,}' -AllMatches -ErrorAction SilentlyContinue
    foreach ($h in $hits) {
        Write-Host ("  !! {0}:{1} 疑似真实 token" -f $h.Path, $h.LineNumber) -ForegroundColor Red
        $leak = $true
    }
}
if ($leak) { throw '发现疑似真实 token，已中止打包（先把密钥移出工作区）' }
Write-Host '  未发现明文 token' -ForegroundColor Green

# 2) 打包
Write-Host "== 打包 $pkg ==" -ForegroundColor Cyan
$existing = $include | Where-Object { Test-Path (Join-Path $root $_) }
Push-Location $root
try {
    & tar -czf $pkg `
        --exclude='__pycache__' --exclude='node_modules' --exclude='*.pyc' `
        --exclude='.git' --exclude='dist' --exclude='*.log' `
        @existing
    if ($LASTEXITCODE -ne 0) { throw "tar 失败（exit $LASTEXITCODE）" }
} finally { Pop-Location }

# 3) 报告
$size = (Get-Item $pkg).Length
"`n== 产出 =="
"  文件: $pkg"
"  体积: {0:N1} MB" -f ($size / 1MB)
"  sha256: " + (Get-FileHash $pkg -Algorithm SHA256).Hash.ToLower()
"`n== 包内顶层 =="
& tar -tzf $pkg | ForEach-Object { ($_ -split '/')[0] } | Sort-Object -Unique | ForEach-Object { "  $_" }
"`n下一步：把该文件拷到 Linux 机器，按 docs/HANDOVER.md 操作。"
