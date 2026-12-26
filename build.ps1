# Build Postachannia: PyInstaller one-folder + bundled Tesseract OCR, then the Inno Setup installer.
# Usage:  powershell -ExecutionPolicy Bypass -File build.ps1                 -> dist\Postachannia + release\Postachannia-Setup-<ver>.exe
#         powershell -ExecutionPolicy Bypass -File build.ps1 -Dist dist_next  (when dist\Postachannia is in use)
#         -Tess <folder with tesseract.exe>   (default: %LOCALAPPDATA%\Programs\Tesseract-OCR or C:\Program Files\Tesseract-OCR)
#         -NoInstaller                         (skip Inno Setup)
param([string]$Dist = "dist", [string]$Tess = "", [switch]$NoInstaller)
$ErrorActionPreference = "Stop"
$app = $PSScriptRoot
$name = "Postachannia"
$data = Join-Path $app "obratky\data"
$work = Join-Path $env:TEMP "obratky-pyi-build"
$ver = (Select-String -Path (Join-Path $app "obratky\__init__.py") -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value

python -m PyInstaller --noconfirm --noconsole --name $name --icon "$data\icon.ico" `
    --distpath (Join-Path $app $Dist) --workpath $work --specpath $work `
    --collect-all tkinterdnd2 --exclude-module sv_ttk `
    --add-data "$data\suppliers.json;obratky\data" `
    --add-data "$data\icon.ico;obratky\data" `
    --add-data "$data\icon.png;obratky\data" `
    --hidden-import xlrd --hidden-import fitz --hidden-import openpyxl --hidden-import PIL.ImageTk `
    --log-level WARN (Join-Path $app "run.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }

# Tesseract -> <dist>\Postachannia\tesseract (only what OCR needs: exe, dll, eng/ukr/osd)
if (-not $Tess) {
    $Tess = Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR"
    if (-not (Test-Path "$Tess\tesseract.exe")) { $Tess = "C:\Program Files\Tesseract-OCR" }
}
$dst = Join-Path $app "$Dist\$name\tesseract"
New-Item -ItemType Directory -Force $dst, "$dst\tessdata" | Out-Null
Copy-Item "$Tess\tesseract.exe", "$Tess\*.dll" $dst -Force
Copy-Item "$Tess\tessdata\eng.traineddata", "$Tess\tessdata\ukr.traineddata", "$Tess\tessdata\osd.traineddata" "$dst\tessdata" -Force
if (Test-Path "$Tess\tessdata\configs") { Copy-Item "$Tess\tessdata\configs" "$dst\tessdata" -Recurse -Force }
Write-Output "OK: $(Join-Path $app "$Dist\$name\$name.exe") (version $ver)"

if (-not $NoInstaller) {
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 не знайдено (https://jrsoftware.org/isdl.php) або запустіть з -NoInstaller" }
    & $iscc "/DAppVersion=$ver" "/DSourceDir=$(Join-Path $app "$Dist\$name")" (Join-Path $app "installer\Postachannia.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed ($LASTEXITCODE)" }
    Write-Output "OK: $(Join-Path $app "release\$name-Setup-$ver.exe")"
}
