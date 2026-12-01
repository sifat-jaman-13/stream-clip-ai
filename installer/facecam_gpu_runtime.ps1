$script:FacecamDmlVersion = "1.24.4"
$script:FacecamPythonVersion = "3.14.10"
$script:FacecamPythonEmbedSha256 = "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159"
$script:FacecamGetPipSha256 = "356e0d0de21cdc348c3394084d90939b85e4246c4d14c76aee6ca4f46646ea98"

function Write-FacecamGpuStatus([string]$Path, [hashtable]$Value) {
    try {
        $json = $Value | ConvertTo-Json -Depth 5 -Compress
        Set-Content -LiteralPath $Path -Value $json -Encoding UTF8
    } catch {
        Write-Host "Could not save facecam GPU setup status: $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

function Test-StreamSnipPhysicalGpu {
    try {
        $adapters = @(Get-CimInstance Win32_VideoController -ErrorAction Stop)
        $physical = @($adapters | Where-Object {
            $_.PNPDeviceID -like "PCI\VEN_*" -and
            $_.Name -notmatch "(?i)Microsoft Basic Display|Remote Display|Indirect Display"
        })
        if ($physical.Count -gt 0) {
            return $physical
        }
    } catch {
        Write-Host "Display adapter inventory failed; checking NVIDIA's driver utility." -ForegroundColor Yellow
    }
    $nvidia = Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($nvidia) {
        try {
            $name = (& $nvidia.Source --query-gpu=name --format=csv,noheader 2>$null | Select-Object -First 1)
            if ($name) {
                return @([pscustomobject]@{ Name = [string]$name; PNPDeviceID = "NVIDIA-SMI" })
            }
        } catch {}
    }
    return @()
}

function Install-FacecamGPUInferenceRuntime([string]$AppDir, [string]$SourceDir) {
    $statusPath = Join-Path $AppDir "facecam-gpu-status.json"
    $adapters = @(Test-StreamSnipPhysicalGpu)
    if ($adapters.Count -eq 0) {
        Write-FacecamGpuStatus $statusPath @{ status = "no_gpu"; provider = "CPU"; python = ""; runtime_version = "" }
        Write-Host "No physical GPU detected; facecam detection will use CPU YuNet." -ForegroundColor Yellow
        return $true
    }

    $adapterNames = @($adapters | ForEach-Object { [string]$_.Name })
    Write-Host ("Physical GPU detected for facecam inference: " + ($adapterNames -join ", ")) -ForegroundColor Cyan
    $runtimeDir = Join-Path $AppDir "facecam-runtime"
    $runtimePython = Join-Path $runtimeDir "python.exe"
    $runtimeVenvPython = Join-Path $runtimeDir "Scripts\python.exe"
    $modelPath = Join-Path $SourceDir "models\face_detection_yunet_2023mar.onnx"
    $workerPath = Join-Path $SourceDir "facecam_gpu_worker.py"
    $runtimeMarker = Join-Path $runtimeDir ".streamsnip-facecam-dml"
    $expectedMarker = "$($script:FacecamDmlVersion)|$($script:FacecamPythonVersion)|$($script:FacecamPythonEmbedSha256)"

    try {
        if (-not (Test-Path -LiteralPath $modelPath) -or -not (Test-Path -LiteralPath $workerPath)) {
            throw "The packaged YuNet model or DirectML worker is missing."
        }

        # Reuse a valid helper runtime; the helper is app-private and separate
        # from the user's selected Python used by the main StreamSnip engine.
        $helperPython = if (Test-Path -LiteralPath $runtimeVenvPython) { $runtimeVenvPython } else { $runtimePython }
        $runtimeValid = $false
        if (Test-Path -LiteralPath $helperPython) {
            $versionText = (& $helperPython -c "import sys;print('.'.join(map(str,sys.version_info[:3])))" 2>$null | Select-Object -First 1)
            $runtimeValid = ([string]$versionText).Trim() -eq $script:FacecamPythonVersion
        }

        if (-not $runtimeValid) {
            if (Test-Path -LiteralPath $runtimeDir) {
                Remove-Item -LiteralPath $runtimeDir -Recurse -Force
            }
            New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
            $zipPath = Join-Path $env:TEMP ("streamsnip-python-" + $script:FacecamPythonVersion + "-embed-amd64.zip")
            $zipUrl = "https://www.python.org/ftp/python/$($script:FacecamPythonVersion)/python-$($script:FacecamPythonVersion)-embed-amd64.zip"
            Write-Host "Installing isolated Python $($script:FacecamPythonVersion) for DirectML facecam inference..." -ForegroundColor Cyan
            & curl.exe -L --retry 3 --retry-delay 2 --connect-timeout 15 --max-time 300 -o $zipPath $zipUrl
            if ($LASTEXITCODE -ne 0) {
                throw "Could not download the isolated Python runtime."
            }
            $actualHash = (Get-Sha256 $zipPath).ToLowerInvariant()
            if ($actualHash -ne $script:FacecamPythonEmbedSha256) {
                throw "The embedded Python package failed SHA-256 verification."
            }
            Expand-Archive -LiteralPath $zipPath -DestinationPath $runtimeDir -Force
            $pthFile = Join-Path $runtimeDir "python314._pth"
            if (-not (Test-Path -LiteralPath $pthFile)) {
                throw "The embedded Python path configuration is missing."
            }
            Set-Content -LiteralPath $pthFile -Value @("python314.zip", ".", "Lib\site-packages", "import site") -Encoding ASCII
            New-Item -ItemType Directory -Force -Path (Join-Path $runtimeDir "Lib\site-packages") | Out-Null
            $helperPython = $runtimePython
        }

        $pipCheck = & $helperPython -c "import importlib.util;print('pip-ready' if importlib.util.find_spec('pip') else 'pip-missing')"
        if ($pipCheck -notcontains "pip-ready") {
            $getPipPath = Join-Path $env:TEMP "streamsnip-get-pip-facecam.py"
            & curl.exe -L --retry 3 --retry-delay 2 --connect-timeout 15 --max-time 180 -o $getPipPath "https://bootstrap.pypa.io/get-pip.py"
            if ($LASTEXITCODE -ne 0) {
                throw "Could not download the pip bootstrap script."
            }
            $getPipHash = (Get-Sha256 $getPipPath).ToLowerInvariant()
            if ($script:FacecamGetPipSha256 -eq "GETPIP_SHA256_TO_PIN" -or $getPipHash -ne $script:FacecamGetPipSha256) {
                throw "The pip bootstrap script failed SHA-256 verification."
            }
            & $helperPython $getPipPath --no-warn-script-location
            if ($LASTEXITCODE -ne 0) {
                throw "Could not bootstrap pip into the private facecam runtime."
            }
        }
        $verifiedPip = & $helperPython -c "import importlib.util;print('pip-ready' if importlib.util.find_spec('pip') else 'pip-missing')"
        if ($verifiedPip -notcontains "pip-ready") {
            throw "pip bootstrap returned success but pip is not importable."
        }

        $savedMarker = if (Test-Path -LiteralPath $runtimeMarker) { (Get-Content -LiteralPath $runtimeMarker -Raw).Trim() } else { "" }
        if ($savedMarker -ne $expectedMarker) {
            Write-Host "Installing the pinned ONNX Runtime DirectML facecam engine..." -ForegroundColor Cyan
            & $helperPython -m pip install --disable-pip-version-check --prefer-binary --force-reinstall "onnxruntime-directml==$($script:FacecamDmlVersion)" "numpy>=2.0,<3"
            if ($LASTEXITCODE -ne 0) {
                throw "Could not install ONNX Runtime DirectML into the private facecam runtime."
            }
            Set-Content -LiteralPath $runtimeMarker -Value $expectedMarker -Encoding ASCII
        }

        $probeOutput = @(& $helperPython $workerPath --model $modelPath --probe 2>&1)
        $probeExit = $LASTEXITCODE
        $probeOutput | ForEach-Object { Write-Host $_ }
        $probePayload = $null
        if ($probeOutput.Count -gt 0) {
            try { $probePayload = ([string]$probeOutput[-1]) | ConvertFrom-Json } catch {}
        }
        if ($probeExit -ne 0 -or -not $probePayload -or $probePayload.ok -ne $true -or $probePayload.provider -ne "DirectML") {
            $probeError = if ($probePayload -and $probePayload.error) { [string]$probePayload.error } else { "DirectML model inference smoke test failed." }
            throw $probeError
        }

        Write-FacecamGpuStatus $statusPath @{
            status = "ready"; provider = "DirectML"; python = $helperPython
            runtime_version = $script:FacecamDmlVersion; adapters = $adapterNames
        }
        Write-Host "DirectML facecam GPU inference passed its real YuNet model smoke test. CPU fallback is disabled." -ForegroundColor Green
        return $true
    } catch {
        $message = $_.Exception.Message
        Write-FacecamGpuStatus $statusPath @{
            status = "error"; provider = "DirectML"; python = $helperPython
            runtime_version = $script:FacecamDmlVersion; adapters = $adapterNames; error = $message
        }
        Write-Host ("Facecam DirectML setup failed: " + $message + ". Facecam detection will report this error and will not fall back to CPU.") -ForegroundColor Yellow
        return $false
    }
}
