# CoWatch'ı başlatır: Tailscale kuruluysa ve kapalıysa açar, sunucuyu proje venv'iyle çalıştırır
# (yeni pencerede, loglar orada) ve odayı tarayıcıda açar. Masaüstü kısayolu bunu çalıştırır.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root '.venv\Scripts\python.exe'
$keyFile = Join-Path $root 'data\access_key.txt'
$tailscale = 'C:\Program Files\Tailscale\tailscale.exe'
$tray = 'C:\Program Files\Tailscale\tailscale-ipn.exe'

# Sunucunun portu, run.py'nin baktığı sırayla: ortam değişkeni, .env, Ayarlar (data\settings.json), 8000.
function Get-CoWatchPort {
    if ($env:PORT -match '^\d+$') { return [int]$env:PORT }
    $dotenv = Join-Path $root '.env'
    if (Test-Path $dotenv) {
        foreach ($line in Get-Content $dotenv -Encoding UTF8) {
            if ($line -match '^\s*PORT\s*=\s*"?(\d+)"?\s*$') { return [int]$Matches[1] }
        }
    }
    $settings = Join-Path $root 'data\settings.json'
    if (Test-Path $settings) {
        try {
            $saved = Get-Content $settings -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($saved.port -as [int]) { return [int]$saved.port }
        } catch { }
    }
    return 8000
}
$port = Get-CoWatchPort

function Wait-Until($test, $seconds) {
    for ($i = 0; $i -lt $seconds; $i++) {
        if (& $test) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Tailscale-Ready {
    $s = (& $tailscale status 2>&1 | Out-String)
    return ($s -notmatch 'starting|NoState|Logged out|Stopped|Health check')
}

function Server-Up {
    return (@(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).Count -gt 0)
}

if (-not (Test-Path $python)) {
    Write-Host "没找到虚拟环境：$python" -ForegroundColor Red
    Write-Host "安装步骤见 README 的 Windows 一节。"
    Read-Host "按 Enter 关闭"
    exit 1
}

# 1. Tailscale (internet linki için gerekli; kurulu değilse oda bu bilgisayarda ve ev ağında açılır)
$hasTailscale = Test-Path $tailscale
$tailscaleWasReady = $hasTailscale -and (Tailscale-Ready)
if (-not $hasTailscale) {
    Write-Host "没装 Tailscale：不会有互联网链接。" -ForegroundColor Yellow
} elseif (-not $tailscaleWasReady) {
    Write-Host "正在打开 Tailscale..."
    if (-not (Get-Process -Name 'tailscale-ipn' -ErrorAction SilentlyContinue)) {
        Start-Process $tray
    }
    if (-not (Wait-Until { Tailscale-Ready } 60)) {
        Write-Host "Tailscale 60 秒内没就绪；互联网链接可能用不了。" -ForegroundColor Yellow
    }
}

# 2. Sunucu
if (Server-Up) {
    Write-Host "CoWatch 已经在运行。"
    if ($hasTailscale -and -not $tailscaleWasReady) {
        Write-Host "注意：Tailscale 是刚打开的。要用互联网链接，请关掉 CoWatch 再重新运行这个快捷方式。" -ForegroundColor Yellow
    }
} else {
    Write-Host "正在启动 CoWatch（新窗口）..."
    Start-Process -FilePath $python -ArgumentList 'run.py' -WorkingDirectory $root
    if (-not (Wait-Until { Server-Up } 90)) {
        Write-Host "服务器 90 秒内没起来。看打开的窗口里的报错。" -ForegroundColor Red
        Read-Host "按 Enter 关闭"
        exit 1
    }
}

# 3. Odayı tarayıcıda aç (anahtar, ilk açılışta data\access_key.txt'ye yazılır)
if (Test-Path $keyFile) {
    $key = (Get-Content $keyFile -Raw).Trim()
    Start-Process "http://localhost:${port}/?k=$key"
    Write-Host "房间已在浏览器打开。朋友链接在打开的窗口里。"
} else {
    Start-Process "http://localhost:${port}/"
}
