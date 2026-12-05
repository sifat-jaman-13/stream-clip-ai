from contextlib import redirect_stdout
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class DesktopShellInstallerTests(unittest.TestCase):
    def test_installer_launches_the_pywebview_shell_after_engine_setup(self):
        installer = (ROOT / "installer" / "StreamSnipAI.iss").read_text(encoding="utf-8")
        self.assertIn("Exec(PowerShellPath, Parameters", installer)
        self.assertIn("ShowCommand, ewWaitUntilTerminated, ResultCode", installer)
        self.assertIn("if WizardSilent then", installer)
        self.assertIn("-NonInteractive", installer)
        self.assertIn("-DesktopShell", installer)
        self.assertIn("ResultCode <> 0", installer)
        self.assertIn('Filename: "{app}\\shell\\{#MyShellExe}"', installer)
        self.assertNotIn("StreamSnip.Desktop", installer)

    def test_setup_writes_shell_config_only_after_models_are_verified(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        shell = (ROOT / "desktop_shell.py").read_text(encoding="utf-8")
        self.assertIn("[switch]$DesktopShell", setup)
        self.assertNotIn("[switch]$NativeDesktop", setup)
        self.assertIn("desktop-shell.json", setup)
        self.assertIn("desktop-shell.json", shell)
        self.assertIn("source_root = $source", setup)
        self.assertIn("python_executable = $runtimePython", setup)
        self.assertIn("data_root = $dataRoot", setup)
        self.assertIn("ffmpeg_executable = $ffmpeg", setup)
        self.assertLess(
            setup.index("Ensure-SpeechModels $runtimePython $speechModelRoot"),
            setup.index("# The pywebview shell reads this config"),
        )

    def test_shell_starts_only_fastapi_and_hosts_the_react_dashboard(self):
        shell = (ROOT / "desktop_shell.py").read_text(encoding="utf-8")
        app = (ROOT / "autoclip.py").read_text(encoding="utf-8")
        api = (ROOT / "api_server.py").read_text(encoding="utf-8")
        self.assertIn('"autoclip.py"', shell)
        self.assertIn('self.base_url + "dashboard/?native=1"', shell)
        self.assertIn('gui="edgechromium"', shell)
        self.assertIn('private_mode=False', shell)
        self.assertIn('storage_path=str(LOCAL_ROOT / "WebView2" / "NativeShellProfile-v2")', shell)
        self.assertIn('window.events.shown', shell)
        self.assertNotIn('func=self._on_webview_ready', shell)
        self.assertIn("create_app(", app)
        self.assertIn("uvicorn.Server", app)
        self.assertIn("class ServiceRequestAdapter", api)
        self.assertNotIn("http.server", app)
        self.assertNotIn("BaseHTTPRequestHandler", app)
        self.assertNotIn("HTML = r", app)

    def test_installer_bundles_the_single_engine_and_react_payload(self):
        installer = (ROOT / "installer" / "StreamSnipAI.iss").read_text(encoding="utf-8")
        for source in (
            'Source: "..\\autoclip.py"',
            'Source: "..\\api_server.py"',
            'Source: "..\\secret_store.py"',
            'Source: "..\\requirements.txt"',
            'Source: "setup_windows.ps1"',
            'Source: "python315_support.ps1"',
            'Source: "..\\dashboard\\dist\\*"',
            'Source: "..\\dist\\StreamSnipAI\\*"',
        ):
            self.assertIn(source, installer)
        self.assertIn('Filename: "{app}\\shell\\{#MyShellExe}"', installer)
        self.assertIn('Name: "{app}\\desktop"', installer)

    def test_installer_includes_existing_product_screenshots(self):
        installer = (ROOT / "installer" / "StreamSnipAI.iss").read_text(encoding="utf-8")
        self.assertIn('Source: "..\\docs\\assets\\product\\*.png"', installer)
        for image in ("dashboard.png", "live-studio.png", "creator-monitoring.png", "clip-library.png", "publishing.png"):
            self.assertTrue((ROOT / "docs" / "assets" / "product" / image).is_file(), image)

    def test_engine_setup_repairs_dependencies_and_verifies_whisper_models(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("Install-StreamSnipDependencies $runtimePython $requirements $python.Version", setup)
        self.assertIn("Test-StreamSnipDependencyConsistency $runtimePython $python.Version", setup)
        self.assertIn('$requiredModules = @("numpy", "faster_whisper"', setup)
        self.assertIn('$requiredModules += "onnxruntime"', setup)
        self.assertIn('$requiredImports += "onnxruntime"', setup)
        self.assertIn('$RuntimeSchema = "8"', setup)
        self.assertIn("Ensure-SpeechModels $runtimePython $speechModelRoot", setup)
        self.assertIn('$speechModelRoot = if ($DesktopShell)', setup)
        self.assertIn('Join-Path $logRoot "Library\\models"', setup)
        self.assertIn("is_valid_model(destination)", setup)
        self.assertIn("ctranslate2.get_cuda_device_count()", setup)
        self.assertIn("CUDA runtime is ready for Whisper inference.", setup)
        self.assertIn("CUDA initialization failed; Whisper will use CPU INT8.", setup)
        self.assertNotIn("throw \"An NVIDIA GPU is installed, but CTranslate2 cannot initialize CUDA", setup)
        self.assertIn("$gpuAdapters = @(", setup)
        self.assertLess(setup.index("$gpuAdapters = @("), setup.index("Find-SupportedPython $requirements"))
        self.assertNotIn("nvidia-cublas-cu12", requirements)
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("nvidia-cublas-cu12", pyproject)
        self.assertIn("nvidia-cuda-runtime-cu12", pyproject)
        self.assertIn("function Test-CudaWheelFiles", setup)
        self.assertIn("function Repair-CudaWheelDependencies", setup)
        self.assertIn("WHISPER_RUNTIME_SMOKE_PASS", setup)
        self.assertIn("ENGINE_TRANSCRIPTION_SMOKE_PASS", setup)
        self.assertIn("CAPTURE_RUNTIME_SMOKE_PASS", setup)
        self.assertIn("RENDER_RUNTIME_SMOKE_PASS", setup)

    def test_cuda_wheel_probe_handles_a_missing_nvidia_namespace(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        function = setup.split("function Test-CudaWheelFiles", 1)[1].split(
            "\nfunction Repair-CudaWheelDependencies", 1
        )[0]
        probe = function.split("$probe = @'\n", 1)[1].split("\n'@", 1)[0]
        output = io.StringIO()

        # On a clean GPU PC, find_spec("nvidia.cublas") raises when the parent
        # "nvidia" namespace has not been installed. The probe must report
        # missing wheel files so setup can install them, not abort with a traceback.
        with patch.object(
            importlib.util,
            "find_spec",
            side_effect=ModuleNotFoundError("No module named 'nvidia'"),
        ):
            with redirect_stdout(output):
                with self.assertRaises(SystemExit) as raised:
                    exec(compile(probe, "<cuda-wheel-probe>", "exec"), {})

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("CUDA wheel DLL check: missing", output.getvalue())
        self.assertIn("nvidia.cublas", output.getvalue())
        self.assertIn("except ModuleNotFoundError", function)

    def test_installer_disables_xet_for_reliable_speech_model_downloads(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        ensure_models = setup.split("function Ensure-SpeechModels", 1)[1].split(
            "\nfunction Save-HuggingFaceSetupSettings", 1
        )[0]
        self.assertIn('$env:HF_HUB_DISABLE_XET = "1"', ensure_models)
        self.assertIn("standard Hugging Face HTTPS downloads", ensure_models)
        self.assertIn("Remove-Item Env:HF_HUB_DISABLE_XET", ensure_models)
        self.assertIn("Using standard Hugging Face HTTPS downloads", ensure_models)

    def test_setup_validates_the_packaged_dashboard_before_optional_authentication(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        build = (ROOT / "build_installer.ps1").read_text(encoding="utf-8")
        self.assertIn('"dashboard\\dist\\index.html"', setup)
        self.assertLess(setup.index("$missingSourceFiles"), setup.rindex("Request-HuggingFaceToken"))
        self.assertIn('(Join-Path $dashboard "dist\\index.html")', build)
        self.assertLess(build.index("npm.cmd run build"), build.index("$required in @("))

    def test_python_installer_avoids_ensurepip_and_pip_cross_interpreter_bootstrap(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        support = (ROOT / "installer" / "python315_support.ps1").read_text(encoding="utf-8")
        compatibility = setup.split("function Test-PythonDependencyCompatibility", 1)[1].split(
            "\nfunction Find-SupportedPython", 1
        )[0]
        runtime_creation = setup.split("if (-not $runtimeMatchesSelectedPython)", 1)[1].split(
            "$requirementsHash", 1
        )[0]
        runtime_reuse = setup.split("$python = Test-SupportedPython $runtimePython", 1)[1].split(
            "if (-not $python -and", 1
        )[0]

        # Compatibility is resolved by the selected interpreter's own pip,
        # without an isolated probe venv or writes to the global environment.
        self.assertIn('"--dry-run"', compatibility)
        self.assertIn('"--ignore-installed"', compatibility)
        self.assertIn('"--report", $reportPath', compatibility)
        self.assertNotIn('"-m", "venv"', compatibility)
        self.assertNotIn("$probeRoot", compatibility)
        self.assertNotIn('"--python"', compatibility)
        self.assertIn("& $runtimePython -m pip --version", runtime_reuse)
        self.assertIn("$python = $null", runtime_reuse)

        # The actual runtime still has isolated site-packages, but pip is copied
        # from the exact base interpreter instead of using ensurepip or pip --python.
        self.assertIn("New-StreamSnipVirtualEnvironment $python $runtime", runtime_creation)
        self.assertIn("function New-StreamSnipVirtualEnvironment", setup)
        self.assertIn('& $runtimePython -m pip --version 2>$null | Out-Null', setup)
        self.assertIn("The existing StreamSnip AI runtime is missing pip; it will be rebuilt.", setup)
        self.assertNotIn('-m pip install --upgrade pip', setup)
        self.assertIn('$runtimePython -m pip --version', setup)
        self.assertIn("Install-StreamSnipBootstrapPip $python $runtimePython", runtime_creation)
        self.assertIn("pip.__file__", support)
        self.assertIn('glob("pip-*.dist-info")', support)
        self.assertIn("Copy-Item", support)
        self.assertIn("& $RuntimePython -m pip --version", support)
        self.assertNotIn('"--python"', support)

    def test_python_315_pip_probe_uses_script_file_for_windows_powershell_quoting(self):
        support = (ROOT / "installer" / "python315_support.ps1").read_text(encoding="utf-8")
        bootstrap = support.split("function Install-StreamSnipBootstrapPip", 1)[1]

        # Windows PowerShell 5.1 strips quotes inside multiline native -c
        # arguments. A real temporary .py file preserves glob's quoted pattern.
        self.assertIn('("streamsnip-pip-probe-"', bootstrap)
        self.assertIn("[IO.File]::WriteAllText($probePath, $probe, $utf8NoBom)", bootstrap)
        self.assertIn('$probeArgs = @($Python.Prefix) + @($probePath)', bootstrap)
        self.assertIn('glob("pip-*.dist-info")', bootstrap)
        self.assertNotIn('@("-c", $probe)', bootstrap)
        self.assertIn('$ErrorActionPreference = "Continue"', bootstrap)
        self.assertIn('Remove-Item -LiteralPath $probePath', bootstrap)

    def test_setup_filters_only_transient_codex_mount_from_process_path(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        filter_function = setup.split("function Remove-UntrustedPathEntries", 1)[1].split(
            "\nfunction Refresh-ProcessPath", 1
        )[0]
        refresh_function = setup.split("function Refresh-ProcessPath", 1)[1].split(
            "\nfunction Get-Sha256", 1
        )[0]

        self.assertIn('[IO.Path]::GetFileName($candidate)', filter_function)
        self.assertIn('[IO.Path]::GetDirectoryName($candidate)', filter_function)
        self.assertIn('$leafName -ieq "bin"', filter_function)
        self.assertIn('$parentName -ieq "Codex"', filter_function)
        self.assertIn('$grandparentName -ieq "OpenAI"', filter_function)
        self.assertIn('$env:Path = $safeEntries -join ";"', filter_function)
        self.assertIn("Remove-UntrustedPathEntries", refresh_function)
        self.assertIn("user and system PATH values were not changed", filter_function)
        self.assertNotIn("SetEnvironmentVariable", filter_function)
    def test_user_python_and_ffmpeg_are_never_claimed_or_removed_without_ownership(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        cleanup = (ROOT / "installer" / "uninstall_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("sys.version_info[:2] >= (3,10)", setup)
        self.assertIn("sys.version_info.releaselevel == 'final'", setup)
        self.assertIn("Sort-Object", setup)
        self.assertNotIn('Mark-DependencyInstalled "python"', setup)
        self.assertIn('Mark-DependencyInstalled "ffmpeg"', setup)
        self.assertIn('if ($null -eq $ownership)', cleanup)
        self.assertIn("shared global Python/FFmpeg packages were left untouched", cleanup)
        self.assertIn("python_installed_by_streamsnip", cleanup)
        self.assertIn("ffmpeg_installed_by_streamsnip", cleanup)

    def test_uninstaller_defaults_to_keep_config_and_continues_after_cleanup_failure(self):
        installer = (ROOT / "installer" / "StreamSnipAI.iss").read_text(encoding="utf-8")
        cleanup = (ROOT / "installer" / "uninstall_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("function InitializeUninstall(): Boolean;", installer)
        self.assertIn("Keep settings and configuration", installer)
        self.assertIn("MB_DEFBUTTON1", installer)
        self.assertIn("IDYES", installer)
        self.assertIn("IDNO", installer)
        self.assertIn("usUninstall", installer)
        self.assertIn("-KeepConfig", installer)
        self.assertIn("-RemoveAllData", installer)
        self.assertIn("Configuration backup retained for retry", cleanup)
        self.assertIn("Remove-PathSafely $localRoot", cleanup)
        self.assertIn("desktop-shell.json", installer)

    def test_repair_preserves_model_cache_and_shared_library_paths(self):
        setup = (ROOT / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        shell = (ROOT / "desktop_shell.py").read_text(encoding="utf-8")
        self.assertIn('Join-Path $logRoot "Library\\models"', setup)
        self.assertIn('Path(os.environ.get("LOCALAPPDATA"', shell)
        self.assertIn('LOCAL_ROOT / "Library"', shell)
        self.assertIn("data_root", shell)
        self.assertIn("STREAMSNIP_DATA_DIR", shell)

    def test_python_315_reuses_existing_interpreter_without_optional_onnxruntime_vad(self):
        root = Path(__file__).resolve().parents[1]
        requirements = (root / "requirements.txt").read_text(encoding="utf-8")
        support = (root / "installer" / "python315_support.ps1").read_text(encoding="utf-8")
        setup = (root / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        profile = support.split("function New-StreamSnipRequirementsProfile", 1)[1].split(
            "function Install-StreamSnipDependencies", 1
        )[0]
        consistency = support.split("function Test-StreamSnipDependencyConsistency", 1)[1].split(
            "function Install-StreamSnipBootstrapPip", 1
        )[0]
        runtime_reuse = setup.split("$python = Test-SupportedPython $runtimePython", 1)[1].split(
            "if (-not $python -and", 1
        )[0]

        onnx_requirement = next(line for line in requirements.splitlines() if line.lower().startswith("onnxruntime"))
        self.assertIn("onnxruntime", onnx_requirement)
        self.assertIn("faster-whisper", profile)
        filter_line = next(line for line in profile.splitlines() if "if ($line -match" in line)
        self.assertIn("faster-whisper|onnxruntime", filter_line)
        self.assertIn("$lines.Add($line)", profile)
        self.assertIn("3.15", consistency)
        self.assertIn("optional ONNX Runtime VAD is unavailable", consistency)
        self.assertIn("Test-PythonDependencyCompatibility $python $requirements", runtime_reuse)
        self.assertIn("Find-SupportedPython $requirements", setup)
        self.assertIn("$requiredModules += \"onnxruntime\"", setup)
        self.assertIn("$requiredImports += \"onnxruntime\"", setup)

    def test_private_python_fallback_uses_verified_embeddable_runtime_and_virtualenv(self):
        root = Path(__file__).resolve().parents[1]
        setup = (root / "installer" / "setup_windows.ps1").read_text(encoding="utf-8")
        install = setup.split("function Install-PythonStable", 1)[1].split(
            "function Invoke-Python", 1
        )[0]
        venv = setup.split("function New-StreamSnipVirtualEnvironment", 1)[1].split(
            "function Install-PythonStable", 1
        )[0]
        self.assertIn("python-3.14.10-embed-amd64.zip", install)
        self.assertIn("90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159", install)
        self.assertIn("python314._pth", install)
        self.assertIn("Lib\\site-packages", install)
        self.assertIn("import site", install)
        self.assertIn("get-pip.py", install)
        self.assertIn("356e0d0de21cdc348c3394084d90939b85e4246c4d14c76aee6ca4f46646ea98", install)
        self.assertIn("pip==26.3", install)
        self.assertIn("virtualenv==21.15.14", install)
        self.assertIn("Test-PythonDependencyCompatibility", install)
        self.assertIn("find_spec('venv')", venv)
        self.assertIn("find_spec('virtualenv')", venv)
        self.assertIn('"--pip", "26.3"', venv)
        support = (root / "installer" / "python315_support.ps1").read_text(encoding="utf-8")
        bootstrap = support.split("function Install-StreamSnipBootstrapPip", 1)[1]
        self.assertIn("$RuntimePython -m pip --version", bootstrap)
        self.assertIn("The isolated runtime already has a working pip bootstrap.", bootstrap)
        self.assertIn("New-StreamSnipVirtualEnvironment $python $runtime", setup)
        self.assertNotIn("Clear-StalePythonRegistration", setup)

    def test_mobile_menu_escape_restores_focus_to_its_toggle(self):
        script = (ROOT / "docs" / "assets" / "site.js").read_text(encoding="utf-8")
        self.assertIn('if (event.key === "Escape" && !menu.hidden)', script)
        self.assertIn("closeMenu();" + chr(10) + "        menuToggle.focus();", script)

    def test_native_bridge_exposes_explicit_windows_plain_text_clipboard_read(self):
        shell = (ROOT / "desktop_shell.py").read_text(encoding="utf-8")
        dashboard_api = (ROOT / "dashboard" / "src" / "api.ts").read_text(encoding="utf-8")
        self.assertIn("def read_clipboard_text(self)", shell)
        self.assertIn("CF_UNICODETEXT", shell)
        self.assertIn("user32.OpenClipboard", shell)
        self.assertIn("user32.CloseClipboard()", shell)
        self.assertIn("read_clipboard_text?: () => Promise<string>", dashboard_api)
        self.assertIn("export async function readClipboardText()", dashboard_api)


if __name__ == "__main__":
    unittest.main()
