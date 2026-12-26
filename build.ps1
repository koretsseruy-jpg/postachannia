# Build Postachannia.exe (PyInstaller one-folder) with the bundled Tesseract OCR.
# Usage:  powershell -ExecutionPolicy Bypass -File build.ps1            -> dist\Postachannia
#         powershell -ExecutionPolicy Bypass -File build.ps1 -Dist dist_next   (when dist\Postachannia is in use)
param([string]$Dist = "dist")
$ErrorActionPreference = "Stop"
$app = $PSScriptRoot
$name = "Postachannia"
$data = Join-Path $app "obratky\data"
$work = Join-Path $env:TEMP "obratky-pyi-build"

python -m PyInstaller --noconfirm --noconsole --name $name --icon "$data\icon.ico" `
    --distpath (Join-Path $app $Dist) --workpath $work --specpath $work `
    --collect-all tkinterdnd2 --exclude-module sv_ttk `
    --add-data "$data\suppliers.json;obratky\data" `
    --add-data "$data\icon.ico;obratky\data" `
    --add-data "$data\icon.png;obratky\data" `
    --hidden-import xlrd --hidden-import fitz --hidden-import openpyxl --hidden-import PIL.ImageTk `
    --log-level WARN (Join-Path $app "run.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }

# Tesseract (installed for the current user) -> <dist>\Postachannia\tesseract
$tess = Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR"
$dst = Join-Path $app "$Dist\$name\tesseract"
New-Item -ItemType Directory -Force $dst, "$dst\tessdata" | Out-Null
Copy-Item "$tess\*.exe", "$tess\*.dll" $dst -Force
Copy-Item "$tess\tessdata\eng.traineddata", "$tess\tessdata\ukr.traineddata", "$tess\tessdata\osd.traineddata" "$dst\tessdata" -Force
Copy-Item "$tess\tessdata\configs" "$dst\tessdata" -Recurse -Force
Write-Output "OK: $(Join-Path $app "$Dist\$name\$name.exe")"
