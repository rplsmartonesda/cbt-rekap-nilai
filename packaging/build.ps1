<#
.SYNOPSIS
    One-command Windows build script for CBT Rekap Nilai (Frontend -> PyInstaller --onedir -> Smoke Test -> Portable ZIP -> Inno Setup + latest.json).
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$GithubRepo = "",
    [string]$ReleaseNotes = "",
    [switch]$SkipTests,
    [switch]$SkipSmokeTest
)

$ErrorActionPreference = "Stop"

$PackagingDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot     = Split-Path -Parent $PackagingDir
$BackendDir   = Join-Path $RepoRoot "backend"
$FrontendDir  = Join-Path $RepoRoot "frontend"
$DistDir      = Join-Path $RepoRoot "dist"
$ReleaseDir   = Join-Path $RepoRoot "release"
$WorkDir      = Join-Path $PackagingDir "build"
$BuildMetaPy  = Join-Path $BackendDir "app\_build_meta.py"
$VenvPython   = Join-Path $BackendDir ".venv\Scripts\python.exe"
$VenvPytest   = Join-Path $BackendDir ".venv\Scripts\pytest.exe"
$VenvPyInst   = Join-Path $BackendDir ".venv\Scripts\pyinstaller.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Virtual environment backend tidak ditemukan di $VenvPython. Buat venv dan install requirements terlebih dahulu."
}

# Resolve version (parameter > config.py default)
if ([string]::IsNullOrWhiteSpace($Version)) {
    $Version = (& $VenvPython -c "import sys; sys.path.insert(0, r'$BackendDir'); from app.config import APP_VERSION; print(APP_VERSION)").Trim()
}
$CleanVersion = $Version.Trim().TrimStart("v", "V")
if ([string]::IsNullOrWhiteSpace($GithubRepo)) {
    $GithubRepo = "rplsmartonesda/cbt-rekap-nilai"
}
Write-Host "=== CBT Rekap Nilai Build Pipeline (v$CleanVersion) ===" -ForegroundColor Cyan

$CreatedBuildMeta = $false
try {
    # 1. Generate icon if missing
    $IconPath = Join-Path $PackagingDir "app_icon.ico"
    if (-not (Test-Path $IconPath)) {
        Write-Host "[1/7] Membuat app_icon.ico dari logo sekolah..." -ForegroundColor Yellow
        & $VenvPython (Join-Path $PackagingDir "make_icon.py")
        if ($LASTEXITCODE -ne 0) { throw "Gagal membuat app_icon.ico." }
    }

    # 2. Inject temporary _build_meta.py when Version or GithubRepo provided
    if (-not [string]::IsNullOrWhiteSpace($Version) -or -not [string]::IsNullOrWhiteSpace($GithubRepo)) {
        Write-Host "[2/7] Menyuntikkan metadata build (_build_meta.py): version=$CleanVersion, repo='$GithubRepo'..." -ForegroundColor Yellow
        $MetaContent = @"
# Auto-generated during packaging build; removed after build completes.
APP_VERSION = "$CleanVersion"
DEFAULT_GITHUB_REPO = "$($GithubRepo.Trim().Trim('/'))"
"@
        Set-Content -Path $BuildMetaPy -Value $MetaContent -Encoding UTF8
        $CreatedBuildMeta = $true
    }

    # 3. Build Offline Frontend (Vite -> backend/static)
    Write-Host "[3/7] Membangun frontend offline (Vite -> backend/static)..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Build frontend Vite gagal." }
    } finally {
        Pop-Location
    }

    # 4. Run pytest quality gate
    if (-not $SkipTests) {
        Write-Host "[4/7] Menjalankan pytest quality gate..." -ForegroundColor Yellow
        Push-Location $BackendDir
        try {
            & $VenvPytest -v
            if ($LASTEXITCODE -ne 0) { throw "Unit/integration tests gagal. Build dihentikan." }
        } finally {
            Pop-Location
        }
    } else {
        Write-Host "[4/7] Melewati pytest (-SkipTests)." -ForegroundColor DarkGray
    }

    # 5. PyInstaller --onedir build
    Write-Host "[5/7] Membangun bundle PyInstaller --onedir (CBTRekapNilai.exe)..." -ForegroundColor Yellow
    if (Test-Path (Join-Path $DistDir "CBTRekapNilai")) {
        Remove-Item -Recurse -Force (Join-Path $DistDir "CBTRekapNilai")
    }
    if (Test-Path $WorkDir) {
        Remove-Item -Recurse -Force $WorkDir
    }
    & $VenvPyInst --noconfirm --clean --distpath $DistDir --workpath $WorkDir (Join-Path $PackagingDir "cbt_rekap_nilai.spec")
    if ($LASTEXITCODE -ne 0) { throw "Build PyInstaller gagal." }

    $BuiltDir = Join-Path $DistDir "CBTRekapNilai"
    $BuiltExe = Join-Path $BuiltDir "CBTRekapNilai.exe"
    if (-not (Test-Path $BuiltExe)) {
        throw "Executable tidak ditemukan di $BuiltExe"
    }

    $TotalBytes = (Get-ChildItem -Recurse -File $BuiltDir | Measure-Object -Property Length -Sum).Sum
    $TotalMB = [math]::Round($TotalBytes / 1MB, 2)
    Write-Host "    Bundle --onedir terbentuk: $BuiltExe (Total ukuran folder: $TotalMB MB)" -ForegroundColor Green

    # 6. Frozen Smoke Test
    if (-not $SkipSmokeTest) {
        Write-Host "[6/7] Menjalankan frozen smoke test (CBTRekapNilai.exe --smoke-close-after 2.0)..." -ForegroundColor Yellow
        $SmokeDataDir = Join-Path $env:TEMP "cbt_rekap_frozen_smoke_$([guid]::NewGuid().ToString('N'))"
        New-Item -ItemType Directory -Force -Path $SmokeDataDir | Out-Null
        $PrevDataDir = $env:CBT_REKAP_DATA_DIR
        try {
            $env:CBT_REKAP_DATA_DIR = $SmokeDataDir
            $proc = Start-Process -FilePath $BuiltExe -ArgumentList "--smoke-close-after", "2.0" -WindowStyle Hidden -PassThru -Wait
            if ($proc.ExitCode -ne 0) {
                throw "Frozen smoke test gagal dengan exit code $($proc.ExitCode)."
            }
            if (-not (Test-Path (Join-Path $SmokeDataDir "cbt_rekap_nilai.db"))) {
                throw "Frozen smoke test selesai tetapi database SQLite tidak terinisialisasi."
            }
            Write-Host "    Frozen smoke test LULUS (exit code 0, SQLite & WebView2 OK)." -ForegroundColor Green
        } finally {
            if ($null -eq $PrevDataDir) { Remove-Item Env:CBT_REKAP_DATA_DIR -ErrorAction SilentlyContinue }
            else { $env:CBT_REKAP_DATA_DIR = $PrevDataDir }
            Remove-Item -Recurse -Force $SmokeDataDir -ErrorAction SilentlyContinue
        }
    } else {
        Write-Host "[6/7] Melewati frozen smoke test (-SkipSmokeTest)." -ForegroundColor DarkGray
    }

    # 7. Package Portable ZIP + Inno Setup Installer (.exe) + latest.json
    Write-Host "[7/7] Membuat paket distribusi di release/..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null

    $PortableZip = Join-Path $ReleaseDir "CBT-Rekap-Nilai-$CleanVersion-portable.zip"
    if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }
    Compress-Archive -Path $BuiltDir -DestinationPath $PortableZip -CompressionLevel Optimal
    $ZipMB = [math]::Round((Get-Item $PortableZip).Length / 1MB, 2)
    Write-Host "    Portable ZIP dibuat: $PortableZip ($ZipMB MB)" -ForegroundColor Green

    # Auto-detect Inno Setup Compiler (ISCC.exe)
    $IsccCmd = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    $IsccPath = if ($IsccCmd) { $IsccCmd.Source } else { $null }
    if (-not $IsccPath) {
        $Candidates = @(
            "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe",
            (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
        )
        foreach ($cand in $Candidates) {
            if (Test-Path $cand) { $IsccPath = $cand; break }
        }
    }

    if ($IsccPath) {
        Write-Host "    Inno Setup terdeteksi ($IsccPath). Mengompilasi installer .exe..." -ForegroundColor Yellow
        & $IsccPath "/DMyAppVersion=$CleanVersion" "/DDistDir=$BuiltDir" "/DOutputDir=$ReleaseDir" (Join-Path $PackagingDir "installer.iss")
        if ($LASTEXITCODE -ne 0) { throw "Kompilasi Inno Setup gagal." }

        $InstallerExe = Join-Path $ReleaseDir "Setup-CBT-Rekap-Nilai-$CleanVersion.exe"
        $ExeMB = [math]::Round((Get-Item $InstallerExe).Length / 1MB, 2)
        Write-Host "    Installer .exe dibuat: $InstallerExe ($ExeMB MB)" -ForegroundColor Green

        $RepoSlug = if (-not [string]::IsNullOrWhiteSpace($GithubRepo)) { $GithubRepo.Trim().Trim("/") } else { "owner/repo" }
        $DownloadUrl = "https://github.com/$RepoSlug/releases/download/v$CleanVersion/Setup-CBT-Rekap-Nilai-$CleanVersion.exe"
        $ManifestPath = Join-Path $ReleaseDir "latest.json"
        & $VenvPython (Join-Path $PackagingDir "generate_manifest.py") `
            --installer $InstallerExe `
            --version $CleanVersion `
            --download-url $DownloadUrl `
            --release-notes $ReleaseNotes `
            --output $ManifestPath
        if ($LASTEXITCODE -ne 0) { throw "Gagal membuat latest.json." }
    } else {
        Write-Host "    [INFO] Inno Setup (ISCC.exe) belum terpasang di mesin lokal." -ForegroundColor DarkYellow
        Write-Host "           Portable ZIP sudah siap dipakai. Untuk membuat Setup .exe lokal," -ForegroundColor DarkYellow
        Write-Host "           pasang Inno Setup 6 (https://jrsoftware.org/isdl.php) atau gunakan GitHub Actions tag v$CleanVersion." -ForegroundColor DarkYellow
    }

    Write-Host "=== BUILD SELESAI SUKSES ===" -ForegroundColor Green
} finally {
    if ($CreatedBuildMeta -and (Test-Path $BuildMetaPy)) {
        Remove-Item -Force $BuildMetaPy -ErrorAction SilentlyContinue
    }
}
