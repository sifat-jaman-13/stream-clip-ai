function New-StreamSnipRequirementsProfile([string]$Version,[string]$RequirementsPath) {
    if ([version]$Version -lt [version]"3.15") { return $RequirementsPath }
    $profilePath = Join-Path $env:TEMP ("streamsnip-py315-" + [guid]::NewGuid().ToString("N") + ".txt")
    $lines = [System.Collections.Generic.List[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($raw in (Get-Content -LiteralPath $RequirementsPath)) {
        $line = [string]$raw
        # Python 3.15 has no supported ONNX Runtime wheel yet. The app disables
        # Faster-Whisper's optional VAD filter when ONNX Runtime is absent.
        if ($line -match '(?i)^[ ]*(faster-whisper|onnxruntime)([<>=!~]|[ ]|$)') { continue }
        $trimmed = $line.Trim()
        if ($trimmed -and -not $seen.Add($trimmed)) { continue }
        $lines.Add($line)
    }
    foreach ($dep in @("av>=11","ctranslate2>=4.0,<5","huggingface-hub>=0.21","tokenizers>=0.13,<1","tqdm>=4","annotated-doc>=0.0.2","anyio>=4.1","attrs>=23.2","annotated-types>=0.6")) {
        $pkg = ($dep -split '[<>=!~ ]')[0]
        $alreadyPresent = $lines | Where-Object { $_ -match "(?i)^[ ]*$([regex]::Escape($pkg))([<>=!~]|[ ]|$)" }
        if (-not $alreadyPresent) { $lines.Add($dep) }
    }
    [IO.File]::WriteAllLines($profilePath,[string[]]$lines.ToArray(),(New-Object System.Text.UTF8Encoding($false)))
    return $profilePath
}
function Install-StreamSnipDependencies([string]$RuntimePython,[string]$RequirementsPath,[string]$Version) {
    $profilePath = New-StreamSnipRequirementsProfile $Version $RequirementsPath
    try {
        & $RuntimePython -m pip install --prefer-binary -r $profilePath
        if ($LASTEXITCODE -ne 0) { throw "Could not install StreamSnip AI dependencies." }
        if ([version]$Version -ge [version]"3.15") {
            & $RuntimePython -m pip install --prefer-binary --no-deps "faster-whisper==1.2.1"
            if ($LASTEXITCODE -ne 0) { throw "Could not install faster-whisper for Python 3.15." }
        }
    } finally { if ($profilePath -ne $RequirementsPath) { Remove-Item -LiteralPath $profilePath -Force -ErrorAction SilentlyContinue } }
}
function Test-StreamSnipDependencyConsistency([string]$RuntimePython,[string]$Version) {
    $output = @(& $RuntimePython -m pip check 2>&1)
    if ($LASTEXITCODE -eq 0) { return $true }
    if ([version]$Version -ge [version]"3.15") {
        # faster-whisper declares ONNX Runtime for its optional Silero VAD path.
        # Python 3.15 has no ONNX Runtime wheel; StreamSnip detects its absence
        # and calls transcribe(vad_filter=False), so tolerate only that one gap.
        $blocking = @($output | Where-Object {
            [string]$_ -notmatch '(?i)^faster-whisper\s+\S+\s+requires\s+onnxruntime,\s+which is not installed\.?$'
        })
        if ($blocking.Count -eq 0) {
            Write-Host "Python 3.15: optional ONNX Runtime VAD is unavailable; transcription will run without VAD." -ForegroundColor Yellow
            return $true
        }
        $output = $blocking
    }
    throw ("The installed Python dependencies are inconsistent: " + ($output -join " "))
}

function Install-StreamSnipBootstrapPip($Python,[string]$RuntimePython) {
    # If virtualenv already seeded the pinned pip wheel, leave it in place.
    # Only use the cross-environment copy path for venvs created with --without-pip.
    $previousErrorActionPreference = $ErrorActionPreference
    $existingPipExitCode = 1
    try {
        $ErrorActionPreference = "Continue"
        $existingPip = & $RuntimePython -m pip --version 2>&1
        $existingPipExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
    if ($existingPipExitCode -eq 0) {
        $existingPip | ForEach-Object { Write-Host $_ }
        Write-Host "The isolated runtime already has a working pip bootstrap." -ForegroundColor Green
        return
    }

    # Reuse pip from the exact same base interpreter selected for the venv.
    # Copying the pure-Python pip package avoids both ensurepip and pip's
    # cross-interpreter --python bootstrap mode, which is unreliable on some
    # CPython 3.15 builds and under Windows PowerShell.
    $probe = @'
import pathlib
import pip

package = pathlib.Path(pip.__file__).resolve().parent
dist_infos = sorted(package.parent.glob("pip-*.dist-info"))
if not dist_infos:
    raise RuntimeError("The selected Python installation has no pip dist-info metadata")
print(package)
print(dist_infos[-1])
'@
    # Windows PowerShell 5.1 strips nested quotes when a multiline
    # source string is passed as a native executable's -c argument. Run the
    # probe from a UTF-8 script file so glob("pip-*.dist-info") arrives intact.
    $probePath = Join-Path $env:TEMP ("streamsnip-pip-probe-" + [guid]::NewGuid().ToString("N") + ".py")
    $previousErrorActionPreference = $ErrorActionPreference
    $probeExitCode = 1
    try {
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($probePath, $probe, $utf8NoBom)
        # PowerShell 5.1 turns native stderr into a terminating ErrorRecord
        # under Stop; Continue lets us retain the complete Python traceback.
        $ErrorActionPreference = "Continue"
        $probeArgs = @($Python.Prefix) + @($probePath)
        $pipPaths = & $Python.File @probeArgs 2>&1
        $probeExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        Remove-Item -LiteralPath $probePath -Force -ErrorAction SilentlyContinue
    }
    if ($probeExitCode -ne 0) {
        $detail = @($pipPaths | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { [string]$_ }
        } | Where-Object { $_ -and $_.Trim() } | Select-Object -Last 5)
        throw ("Could not locate pip in the selected Python installation: " + ($detail -join " | "))
    }

    $pathLines = @($pipPaths | ForEach-Object { [string]$_ } | Where-Object { $_.Trim() })
    if ($pathLines.Count -lt 2) {
        throw "The selected Python installation did not report both the pip package and its dist-info directory."
    }
    $basePipPackage = [IO.Path]::GetFullPath($pathLines[0].Trim())
    $basePipDistInfo = [IO.Path]::GetFullPath($pathLines[1].Trim())
    if (-not (Test-Path -LiteralPath $basePipPackage -PathType Container) -or
        -not (Test-Path -LiteralPath $basePipDistInfo -PathType Container)) {
        throw "The selected Python installation's pip files are incomplete; cannot seed the isolated runtime."
    }

    $runtimeScripts = Split-Path -Parent $RuntimePython
    $runtimeRoot = Split-Path -Parent $runtimeScripts
    $runtimeSitePackages = Join-Path $runtimeRoot "Lib\site-packages"
    $runtimePipPackage = Join-Path $runtimeSitePackages "pip"
    $runtimePipDistInfo = Join-Path $runtimeSitePackages (Split-Path -Leaf $basePipDistInfo)

    New-Item -ItemType Directory -Force -Path $runtimeSitePackages | Out-Null
    if (Test-Path -LiteralPath $runtimePipPackage) {
        Remove-Item -LiteralPath $runtimePipPackage -Recurse -Force
    }
    if (Test-Path -LiteralPath $runtimePipDistInfo) {
        Remove-Item -LiteralPath $runtimePipDistInfo -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $runtimePipPackage | Out-Null
    Copy-Item -Path (Join-Path $basePipPackage "*") -Destination $runtimePipPackage -Recurse -Force
    Copy-Item -LiteralPath $basePipDistInfo -Destination $runtimePipDistInfo -Recurse -Force

    $verification = & $RuntimePython -m pip --version 2>&1
    $verificationExitCode = $LASTEXITCODE
    if ($verificationExitCode -ne 0) {
        $detail = @($verification | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { [string]$_ }
        } | Where-Object { $_ -and $_.Trim() } | Select-Object -Last 5)
        throw ("The isolated runtime could not load its copied pip module: " + ($detail -join " | "))
    }
    $verification | ForEach-Object { Write-Host $_ }
}

        })
        if ($blocking.Count -eq 0) {
            Write-Host "Python 3.15: optional ONNX Runtime VAD is unavailable; transcription will run without VAD." -ForegroundColor Yellow
            return $true
        }
        $output = $blocking
    }
    throw ("The installed Python dependencies are inconsistent: " + ($output -join " "))
}

function Install-StreamSnipBootstrapPip($Python,[string]$RuntimePython) {
    # If virtualenv already seeded the pinned pip wheel, leave it in place.
    # Only use the cross-environment copy path for venvs created with --without-pip.
    $previousErrorActionPreference = $ErrorActionPreference
    $existingPipExitCode = 1
    try {
        $ErrorActionPreference = "Continue"
        $existingPip = & $RuntimePython -m pip --version 2>&1
        $existingPipExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
    if ($existingPipExitCode -eq 0) {
        $existingPip | ForEach-Object { Write-Host $_ }
        Write-Host "The isolated runtime already has a working pip bootstrap." -ForegroundColor Green
        return
    }

    # Reuse pip from the exact same base interpreter selected for the venv.
    # Copying the pure-Python pip package avoids both ensurepip and pip's
    # cross-interpreter --python bootstrap mode, which is unreliable on some
    # CPython 3.15 builds and under Windows PowerShell.
    $probe = @'
import pathlib
import pip

package = pathlib.Path(pip.__file__).resolve().parent
dist_infos = sorted(package.parent.glob("pip-*.dist-info"))
if not dist_infos:
    raise RuntimeError("The selected Python installation has no pip dist-info metadata")
print(package)
print(dist_infos[-1])
'@
    # Windows PowerShell 5.1 strips nested quotes when a multiline
    # source string is passed as a native executable's -c argument. Run the
    # probe from a UTF-8 script file so glob("pip-*.dist-info") arrives intact.
    $probePath = Join-Path $env:TEMP ("streamsnip-pip-probe-" + [guid]::NewGuid().ToString("N") + ".py")
    $previousErrorActionPreference = $ErrorActionPreference
    $probeExitCode = 1
    try {
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($probePath, $probe, $utf8NoBom)
        # PowerShell 5.1 turns native stderr into a terminating ErrorRecord
        # under Stop; Continue lets us retain the complete Python traceback.
        $ErrorActionPreference = "Continue"
        $probeArgs = @($Python.Prefix) + @($probePath)
        $pipPaths = & $Python.File @probeArgs 2>&1
        $probeExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        Remove-Item -LiteralPath $probePath -Force -ErrorAction SilentlyContinue
    }
    if ($probeExitCode -ne 0) {
        $detail = @($pipPaths | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { [string]$_ }
        } | Where-Object { $_ -and $_.Trim() } | Select-Object -Last 5)
        throw ("Could not locate pip in the selected Python installation: " + ($detail -join " | "))
    }

    $pathLines = @($pipPaths | ForEach-Object { [string]$_ } | Where-Object { $_.Trim() })
    if ($pathLines.Count -lt 2) {
        throw "The selected Python installation did not report both the pip package and its dist-info directory."
    }
    $basePipPackage = [IO.Path]::GetFullPath($pathLines[0].Trim())
    $basePipDistInfo = [IO.Path]::GetFullPath($pathLines[1].Trim())
    if (-not (Test-Path -LiteralPath $basePipPackage -PathType Container) -or
        -not (Test-Path -LiteralPath $basePipDistInfo -PathType Container)) {
        throw "The selected Python installation's pip files are incomplete; cannot seed the isolated runtime."
    }

    $runtimeScripts = Split-Path -Parent $RuntimePython
    $runtimeRoot = Split-Path -Parent $runtimeScripts
    $runtimeSitePackages = Join-Path $runtimeRoot "Lib\site-packages"
    $runtimePipPackage = Join-Path $runtimeSitePackages "pip"
    $runtimePipDistInfo = Join-Path $runtimeSitePackages (Split-Path -Leaf $basePipDistInfo)

    New-Item -ItemType Directory -Force -Path $runtimeSitePackages | Out-Null
    if (Test-Path -LiteralPath $runtimePipPackage) {
        Remove-Item -LiteralPath $runtimePipPackage -Recurse -Force
    }
    if (Test-Path -LiteralPath $runtimePipDistInfo) {
        Remove-Item -LiteralPath $runtimePipDistInfo -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $runtimePipPackage | Out-Null
    Copy-Item -Path (Join-Path $basePipPackage "*") -Destination $runtimePipPackage -Recurse -Force
    Copy-Item -LiteralPath $basePipDistInfo -Destination $runtimePipDistInfo -Recurse -Force

    $verification = & $RuntimePython -m pip --version 2>&1
    $verificationExitCode = $LASTEXITCODE
    if ($verificationExitCode -ne 0) {
        $detail = @($verification | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { [string]$_ }
        } | Where-Object { $_ -and $_.Trim() } | Select-Object -Last 5)
        throw ("The isolated runtime could not load its copied pip module: " + ($detail -join " | "))
    }
    $verification | ForEach-Object { Write-Host $_ }
}
