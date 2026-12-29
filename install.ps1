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
        if (Test-Path $app) { Remove-Item -Recurse -Force $app }
        [Environment]::SetEnvironmentVariable('Path', ($others -join ';'), 'User')
        Write-Host "Removed $app. Logs stay in $HOME\.fast-device-use; delete it if you do not need them."
        return
    }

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
        if (Test-Path $app) { Remove-Item -Recurse -Force $app }
        New-Item -ItemType Directory -Force -Path (Split-Path $app) | Out-Null
        Move-Item (Join-Path $tmp 'fast-device-use') $app
    } finally {
        Remove-Item -Recurse -Force $tmp
    }
    [Environment]::SetEnvironmentVariable('Path', (($others + $app) -join ';'), 'User')
    $env:Path = "$env:Path;$app"
    Write-Host "Installed $(& (Join-Path $app 'fast-device-use.exe') --version) to $app"
    Write-Host 'Next: fast-device-use devices   (new terminals pick up PATH automatically)'
}
