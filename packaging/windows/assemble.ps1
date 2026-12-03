<#
.SYNOPSIS
  Completes the PyInstaller output folder: data folders next to sp.exe, ffmpeg, rubberband, version file.
.EXAMPLE
  pwsh packaging/windows/assemble.ps1 -Dist dist/pyvideotrans-vi -Variant gpu -Version v4.19-vi
#>
param(
    [Parameter(Mandatory = $true)][string]$Dist,
    [Parameter(Mandatory = $true)][ValidateSet('gpu', 'cpu')][string]$Variant,
    [Parameter(Mandatory = $true)][string]$Version
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path "$PSScriptRoot/../..").Path
$Dist = (Resolve-Path $Dist).Path
if (-not (Test-Path "$Dist/sp.exe") -or -not (Test-Path "$Dist/cli.exe")) { throw "sp.exe / cli.exe not found in $Dist" }

# 1. videotrans/ data next to the exe: the app reads ROOT_DIR/videotrans/{styles,language,voicejson,prompts,...}
#    and FunASR loads ROOT_DIR/videotrans/codes/model.py as remote code, so keep codes/*.py as well.
$src = Join-Path $Root 'videotrans'
$dst = Join-Path $Dist 'videotrans'
Get-ChildItem $src -Recurse -File | Where-Object {
    $_.FullName -notmatch '\\__pycache__\\' -and ($_.Extension -ne '.py' -or $_.FullName -match '\\videotrans\\codes\\')
} | ForEach-Object {
    $rel = $_.FullName.Substring($src.Length + 1)
    $target = Join-Path $dst $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    Copy-Item $_.FullName $target -Force
}
# runtime-generated user files must not ship
foreach ($f in 'params.json', 'cfg.json', 'codec.json', 'ass.json', 'languages.json', 'webui_state.json', 'devices.json', 'glossary.txt') {
    Remove-Item (Join-Path $dst $f), (Join-Path $dst "$f.bak") -ErrorAction SilentlyContinue
}

# 2. reference audios used by F5-TTS & co.
Copy-Item (Join-Path $Root 'f5-tts') (Join-Path $Dist 'f5-tts') -Recurse -Force

# 3. empty folders the app expects
foreach ($d in 'models', 'logs', 'tmp', 'output') { New-Item -ItemType Directory -Force -Path (Join-Path $Dist $d) | Out-Null }

# 4. ffmpeg / ffprobe (BtbN GPL build, same source as videotrans/task/update_ffmpeg.py)
$ff = Join-Path $Dist 'ffmpeg'
New-Item -ItemType Directory -Force -Path $ff | Out-Null
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("pvt-" + [guid]::NewGuid())
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
# BtbN keeps only the last few release branches under "latest"; prefer 8.1, else the newest one.
# Asset names changed over time (ffmpeg-n8.1-latest-win64-gpl-8.1.zip, ffmpeg-n8.1.4-win64-gpl-8.1.zip,
# ffmpeg-n9.1-7-g<sha>-win64-gpl-9.1.zip): rely only on the branch at the end. The master build
# (ffmpeg-N-...-win64-gpl.zip) and the -shared builds do not match.
$headers = @{ 'User-Agent' = 'pyvideotrans-build' }
if ($env:GITHUB_TOKEN) { $headers['Authorization'] = "Bearer $env:GITHUB_TOKEN" }
$branchRe = '^ffmpeg-n[0-9][\w.\-]*-win64-gpl-(\d+\.\d+)\.zip$'
$assets = (Invoke-RestMethod 'https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest' -Headers $headers).assets |
    Where-Object { $_.name -cmatch $branchRe }
$pick = $assets | Where-Object { $_.name -cmatch '-win64-gpl-8\.1\.zip$' } | Select-Object -First 1
if (-not $pick) { $pick = $assets | Sort-Object { [version]($_.name -creplace $branchRe, '$1') } | Select-Object -Last 1 }
if (-not $pick) { throw 'no win64-gpl ffmpeg build found on BtbN/FFmpeg-Builds' }
Write-Host "ffmpeg: $($pick.name)"
Invoke-WebRequest $pick.browser_download_url -OutFile "$tmp/ffmpeg.zip"
Expand-Archive "$tmp/ffmpeg.zip" -DestinationPath "$tmp/ffmpeg"
Get-ChildItem "$tmp/ffmpeg" -Recurse -Include ffmpeg.exe, ffprobe.exe | Copy-Item -Destination $ff -Force
if (-not (Test-Path "$ff/ffmpeg.exe") -or -not (Test-Path "$ff/ffprobe.exe")) { throw 'ffmpeg download failed' }

# 5. rubberband CLI (better audio time-stretch; the app falls back to ffmpeg without it)
try {
    $rbUrl = 'https://breakfastquay.com/files/releases/rubberband-4.0.0-gpl-executable-windows.zip'
    Invoke-WebRequest $rbUrl -OutFile "$tmp/rubberband.zip"
    Expand-Archive "$tmp/rubberband.zip" -DestinationPath "$tmp/rubberband"
    Get-ChildItem "$tmp/rubberband" -Recurse -File -Include *.exe, *.dll | Copy-Item -Destination $ff -Force
} catch {
    Write-Warning "rubberband not bundled: $_"
}
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue

# 5b. text detection model for "Cover original subtitles" (~5 MB, Apache-2.0, PaddleOCR PP-OCRv4).
# The app downloads it on first use when missing, so a failure here is not fatal.
try {
    $ocr = Join-Path $Dist 'models/ocr'
    New-Item -ItemType Directory -Force -Path $ocr | Out-Null
    Invoke-WebRequest 'https://huggingface.co/SWHL/RapidOCR/resolve/main/PP-OCRv4/ch_PP-OCRv4_det_infer.onnx' -OutFile "$ocr/ch_PP-OCRv4_det_infer.onnx"
} catch {
    Write-Warning "text detection model not bundled: $_"
}

# 5c. models of film mode: voice/music separation (spleeter, the default) and built-in speaker
# diarization. They vanished from the HF repo the app downloads from (Nov 2026), so they are
# bundled from their publisher (sherpa-onnx). Not fatal: the app has the same fallback.
try {
    $onnx = Join-Path $Dist 'models/onnx'
    New-Item -ItemType Directory -Force -Path $onnx | Out-Null
    $tmpm = Join-Path ([IO.Path]::GetTempPath()) ("pvt-m-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Force -Path $tmpm | Out-Null
    Invoke-WebRequest 'https://github.com/k2-fsa/sherpa-onnx/releases/download/source-separation-models/sherpa-onnx-spleeter-2stems-fp16.tar.bz2' -OutFile "$tmpm/spleeter.tar.bz2"
    tar -xjf "$tmpm/spleeter.tar.bz2" -C $tmpm
    Copy-Item "$tmpm/sherpa-onnx-spleeter-2stems-fp16/vocals.fp16.onnx", "$tmpm/sherpa-onnx-spleeter-2stems-fp16/accompaniment.fp16.onnx" -Destination $onnx -Force
    Invoke-WebRequest 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_large_sv_zh-cn_3dspeaker_16k.onnx' -OutFile "$onnx/3dspeaker_speech_eres2net_large_sv_zh-cn_3dspeaker_16k.onnx"
    Invoke-WebRequest 'https://huggingface.co/mortimerme/repocollect/resolve/main/onnx/seg_model.onnx?download=true' -OutFile "$onnx/seg_model.onnx"
    Remove-Item $tmpm -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem $onnx | Format-Table Name, @{n='MB';e={[math]::Round($_.Length/1MB,1)}}
} catch {
    Write-Warning "film mode models not bundled: $_"
}

# 6. version / variant info
@"
pyVideoTrans $Version ($Variant)
Built: $(Get-Date -Format 'yyyy-MM-dd HH:mm') UTC
Commit: $env:GITHUB_SHA
"@ | Set-Content -Encoding utf8 (Join-Path $Dist 'version.txt')
Copy-Item (Join-Path $PSScriptRoot 'README_VI.txt') (Join-Path $Dist 'HUONG_DAN.txt') -Force

$size = (Get-ChildItem $Dist -Recurse -File | Measure-Object -Sum Length).Sum / 1GB
Write-Host ("Assembled {0} ({1:N2} GB)" -f $Dist, $size)
