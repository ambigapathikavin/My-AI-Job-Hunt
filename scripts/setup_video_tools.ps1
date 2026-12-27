# Helper: Clone the 3 exact free tools mentioned in the video into external/
# Usage: powershell -ExecutionPolicy Bypass -File scripts/setup_video_tools.ps1

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$ext = Join-Path $root "external"
New-Item -ItemType Directory -Force -Path $ext | Out-Null

Write-Host "=== Setting up the 3 free video tools ===" -ForegroundColor Cyan

# 1. Career-Ops
$careerOpsDir = Join-Path $ext "career-ops"
if (-not (Test-Path $careerOpsDir)) {
    Write-Host "[1/3] Cloning career-ops-hq/career-ops..." -ForegroundColor Green
    git clone --depth 1 https://github.com/career-ops-hq/career-ops.git $careerOpsDir
} else {
    Write-Host "[1/3] career-ops already cloned." -ForegroundColor Yellow
}

# 2. Freehire (source reference — Docker optional)
$freehireDir = Join-Path $ext "freehire"
if (-not (Test-Path $freehireDir)) {
    Write-Host "[2/3] Cloning strelov1/freehire..." -ForegroundColor Green
    git clone --depth 1 https://github.com/strelov1/freehire.git $freehireDir
} else {
    Write-Host "[2/3] freehire already cloned." -ForegroundColor Yellow
}

# 3. JobSpy (also installed via pip in requirements.txt)
$jobspyDir = Join-Path $ext "JobSpy"
if (-not (Test-Path $jobspyDir)) {
    Write-Host "[3/3] Cloning speedyapply/JobSpy..." -ForegroundColor Green
    git clone --depth 1 https://github.com/speedyapply/JobSpy.git $jobspyDir
} else {
    Write-Host "[3/3] JobSpy already cloned." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Installing Python dependencies (including python-jobspy)..." -ForegroundColor Cyan
python -m pip install -r (Join-Path $root "requirements.txt")

Write-Host ""
Write-Host "Done! Optional: to initialize Career-Ops interactively, run:" -ForegroundColor Green
Write-Host "  cd external\career-ops && npm install"
Write-Host "Note: Freehire self-hosting requires Docker; our pipeline already queries public Greenhouse/Lever/Ashby ATS boards directly with zero Docker!"
