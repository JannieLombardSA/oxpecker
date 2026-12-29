# Builds the installer for Windows. GitHub runs this (see release.yml).
# It needs Python, Git, Inno Setup 6 and the GitHub command "gh".
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$Here = (Get-Location).Path
$Version = python -c "import oxpecker; print(oxpecker.__version__)"

# The other programs, always the same versions
New-Item -ItemType Directory -Force build/get, build/tools/poppler, build/tools/llama, build/tools/csl, dist | Out-Null
gh release download v26.09.0-0 --repo oschwartz10612/poppler-windows --pattern "*.zip" --dir build/get
gh release download b13805 --repo ggml-org/llama.cpp --pattern "llama-b13805-bin-win-vulkan-x64.zip" --dir build/get
Expand-Archive (Get-Item build/get/Release-*.zip) build/get/poppler
Expand-Archive (Get-Item build/get/llama-*.zip) build/get/llama
$Bin = (Get-ChildItem build/get/poppler -Recurse -Filter pdftotext.exe).DirectoryName
Copy-Item "$Bin/*.dll", "$Bin/pdftotext.exe", "$Bin/pdftohtml.exe", "$Bin/pdftoppm.exe" build/tools/poppler
$Engine = (Get-ChildItem build/get/llama -Recurse -Filter llama-server.exe).DirectoryName
Copy-Item "$Engine/*.dll", "$Engine/llama-server.exe" build/tools/llama

# The reference styles
git clone --quiet --depth 1 https://github.com/citation-style-language/styles build/get/styles
git clone --quiet --depth 1 https://github.com/citation-style-language/locales build/get/locales
New-Item -ItemType Directory -Force build/tools/csl/styles, build/tools/csl/locales | Out-Null
Copy-Item build/get/styles/*.csl build/tools/csl/styles
Copy-Item build/get/locales/locales-en-*.xml build/tools/csl/locales

python tools/windows/make_icon.py build/oxpecker.ico
python -m PyInstaller --noconfirm --clean --log-level WARN `
    --name Oxpecker --windowed --icon "$Here/build/oxpecker.ico" `
    --paths . --python-option "X utf8_mode=1" `
    --add-data "$Here/oxpecker/lang;oxpecker/lang" `
    --add-data "$Here/oxpecker/data;oxpecker/data" `
    --add-data "$Here/oxpecker/resources;oxpecker/resources" `
    --add-data "$Here/build/tools;tools" `
    --distpath build/app --workpath build/work --specpath build `
    tools/windows/start.py

# The finished app must be able to do its work
$Report = Join-Path (Get-Location) "build/selftest.txt"
$Test = Start-Process build/app/Oxpecker/Oxpecker.exe "--selftest `"$Report`"" -PassThru -Wait
Get-Content $Report
if ($Test.ExitCode -ne 0) { exit 1 }

& "${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe" /Qp "/DVersion=$Version" tools/windows/oxpecker.iss
