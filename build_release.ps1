$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = (Get-Command python).Source
}

Write-Host "==> 1. 检查 PyInstaller..." -ForegroundColor Cyan
& $Python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "正在安装 PyInstaller..." -ForegroundColor Yellow
    & $Python -m pip install pyinstaller
}

Write-Host "==> 2. 运行单元测试..." -ForegroundColor Cyan
$env:QT_QPA_PLATFORM = "offscreen"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) {
    throw "单元测试未通过，已终止打包。"
}

Write-Host "==> 3. 使用 PyInstaller 构建目录版可执行程序..." -ForegroundColor Cyan
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue "build", "dist", "release"
& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name "AITokenCalendar" `
    --icon "assets\app_icon.ico" `
    --add-data "assets\app_icon.ico;assets" `
    --add-data "assets\app_icon.png;assets" `
    "main.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller 打包失败。"
}

New-Item -ItemType Directory -Force -Path "release" | Out-Null

Write-Host "==> 4. 编译 Windows 安装包 (Inno Setup)..." -ForegroundColor Cyan
$iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if ($iscc) {
    $ver = if ($env:APP_VERSION) {
        $env:APP_VERSION
    } else {
        (& $Python -c "import config; print(config.APP_VERSION)").Trim()
    }
    & $iscc "/DAppVersion=$ver" "installer\windows_setup.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup 编译安装包失败。"
    }
    Write-Host "Windows 安装包生成完成: $(Join-Path $Root 'release\AI-Token-Calendar-Setup-win64.exe')" -ForegroundColor Green
} else {
    Write-Host "未检测到 Inno Setup (ISCC.exe)，已回退生成绿色免安装压缩包..." -ForegroundColor Yellow
    $ZipPath = Join-Path $Root "release\AI-Token-Calendar-win64-portable.zip"
    Compress-Archive -Path "dist\AITokenCalendar", "README.md", "LICENSE" -DestinationPath $ZipPath -Force
    Write-Host "绿色版生成完成: $ZipPath" -ForegroundColor Green
}
