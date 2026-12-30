# Installs fast-device-use for the current user (Windows x64). No admin rights, no Python needed.
#   irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
# Uninstall: $env:FAST_DEVICE_USE_UNINSTALL=1; irm <same url> | iex
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $base = if ($env:FAST_DEVICE_USE_BASE_URL) { $env:FAST_DEVICE_USE_BASE_URL } else { 'https://github.com/bamin0422/fast-device-use/releases/latest/download' }
    $app = Join-Path $env:LOCALAPPDATA 'Programs\fast-device-use'
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $others = @($userPath -split ';' | Where-Object { $_ -and $_ -ne $app })

    if ($env:FAST_DEVICE_USE_UNINSTALL) {
        foreach ($dir in $app, "$app.new", "$app.old") { if (Test-Path $dir) { Remove-Item -Recurse -Force $dir } }
        [Environment]::SetEnvironmentVariable('Path', ($others -join ';'), 'User')
        Write-Host "Removed $app. Logs stay in $HOME\.fast-device-use; delete it if you do not need them."
        return
    }

    # Windows 10 or later on x64. The release has no Arm64 build, and x64 emulation on Arm64 has not been checked.
    $os = [Environment]::OSVersion.Version
    if ($os.Major -lt 10) { throw "fast-device-use needs Windows 10 or later (x64). This PC has Windows $os. Nothing was downloaded." }
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($arch -ne 'AMD64') { throw "fast-device-use needs an x64 (AMD64) PC. This PC is $arch. Nothing was downloaded." }

    $asset = 'fast-device-use-windows-x64.zip'
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Path $tmp | Out-Null
    try {
        Write-Host "Downloading $asset"
        foreach ($name in $asset, "$asset.sha256") {
            if (Test-Path $base) { Copy-Item (Join-Path $base $name) (Join-Path $tmp $name) }
            else { Invoke-WebRequest -UseBasicParsing -Uri "$base/$name" -OutFile (Join-Path $tmp $name) }
        }
        $expected = ((Get-Content (Join-Path $tmp "$asset.sha256") -Raw) -split '\s+')[0]
        $actual = (Get-FileHash -Algorithm SHA256 (Join-Path $tmp $asset)).Hash
        if ($actual -ne $expected) { throw "Checksum mismatch for $asset. Nothing was installed." }
        Expand-Archive -Path (Join-Path $tmp $asset) -DestinationPath $tmp
        New-Item -ItemType Directory -Force -Path (Split-Path $app) | Out-Null
        foreach ($old in "$app.new", "$app.old") { if (Test-Path $old) { Remove-Item -Recurse -Force $old } }
        Move-Item (Join-Path $tmp 'fast-device-use') "$app.new"
        # Run the new copy before touching the installed one, so a broken download never replaces a working install.
        # Under 'Stop', Windows PowerShell 5.1 turns any stderr line of a native program into an error, so judge by the exit code.
        $ErrorActionPreference = 'Continue'
        $version = & (Join-Path "$app.new" 'fast-device-use.exe') --version 2>&1 | Out-String
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($code -ne 0) {
            Remove-Item -Recurse -Force "$app.new"
            throw "The downloaded program did not start on this PC, so nothing was changed: $version"
        }
        $version = $version.Trim()
        if (Test-Path $app) { Move-Item $app "$app.old" }
        try { Move-Item "$app.new" $app }
        catch {
            if (Test-Path "$app.old") { Move-Item "$app.old" $app }
            throw "Could not move the new files into $app. The previous install was restored. $_"
        }
        if (Test-Path "$app.old") { Remove-Item -Recurse -Force "$app.old" }
    } finally {
        Remove-Item -Recurse -Force $tmp
    }
    [Environment]::SetEnvironmentVariable('Path', (($others + $app) -join ';'), 'User')
    $env:Path = "$env:Path;$app"
    Write-Host "Installed $version to $app"
    Write-Host 'Next: fast-device-use devices   (new terminals pick up PATH automatically)'
}
