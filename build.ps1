$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = if (Test-Path -LiteralPath (Join-Path $PSScriptRoot '.venv\Scripts\python.exe')) {
  Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
} else {
  'python'
}
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot '.build/cache'
& $python -m PyInstaller --noconfirm --onefile --windowed --name '企微日报' --version-file 'version_info.txt' --distpath . --workpath .build/work --specpath . --add-data '使用说明.txt;.' --exclude-module matplotlib --exclude-module IPython --exclude-module pytest --exclude-module scipy --exclude-module PySide6 --exclude-module PyQt5 --exclude-module PyQt6 --hidden-import win32timezone --hidden-import encodings.gb18030 app.pyw
if ($LASTEXITCODE) { throw "Build error $LASTEXITCODE" }
