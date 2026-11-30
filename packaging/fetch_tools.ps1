# Baixa as ferramentas que vão dentro do instalador para build/tools:
#   ffmpeg.exe  - do pacote imageio-ffmpeg (já instalado pelo requirements.txt)
#   yt-dlp.exe  - versão oficial; o programa a atualiza sozinho depois de instalado
#   deno.exe    - runtime JavaScript que o yt-dlp precisa para o YouTube
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $root 'build\tools'
New-Item -ItemType Directory -Force -Path $tools | Out-Null

$ffmpeg = python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
Copy-Item $ffmpeg (Join-Path $tools 'ffmpeg.exe') -Force

Invoke-WebRequest 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe' `
    -OutFile (Join-Path $tools 'yt-dlp.exe')

$zip = Join-Path $env:TEMP 'deno.zip'
Invoke-WebRequest 'https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip' `
    -OutFile $zip
Expand-Archive $zip -DestinationPath $tools -Force

foreach ($exe in 'ffmpeg.exe', 'yt-dlp.exe', 'deno.exe') {
    $path = Join-Path $tools $exe
    if (-not (Test-Path $path)) { throw "faltou $exe" }
    $version = (& $path --version 2>&1 | Select-Object -First 1)
    Write-Output ("{0,-11} {1,6:N1} MB  {2}" -f $exe, ((Get-Item $path).Length / 1MB), $version)
}
