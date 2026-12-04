$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $projectRoot '.runtime'
$nodeVersion = '24.23.0'
$packageName = "node-v${nodeVersion}-win-x64"
# Published in the SHASUMS for this Node.js release.
$archiveHash = '7f8cb5585b380e593928948c25f94dedea987f5f5a8d51fbbf3b2a1511cc8772'
$nodeDirectory = Join-Path $runtimeRoot $packageName
$windowsTools = Join-Path $env:SystemRoot 'System32'

function Test-NodeVersion([string]$Executable) {
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $false }
    try {
        $version = [string](& $Executable --version 2>$null)
        return (
            $LASTEXITCODE -eq 0 -and $version -match '^v(\d+)\.(\d+)\.\d+$' -and
            ([int]$Matches[1] -gt 22 -or ([int]$Matches[1] -eq 22 -and [int]$Matches[2] -ge 12))
        )
    } catch {
        return $false
    }
}

function Test-PortableNode([string]$Directory) {
    return (
        (Test-Path -LiteralPath (Join-Path $Directory 'npm.cmd') -PathType Leaf) -and
        (Test-Path -LiteralPath (Join-Path $Directory 'node_modules\npm\bin\npm-cli.js') -PathType Leaf) -and
        (Test-NodeVersion (Join-Path $Directory 'node.exe'))
    )
}

function Get-ArchiveHash([string]$Archive) {
    $stream = [IO.File]::OpenRead($Archive)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '')
    } finally {
        $algorithm.Dispose()
        $stream.Dispose()
    }
}

function Install-PortableNode {
    $architecture = $env:PROCESSOR_ARCHITEW6432
    if (-not $architecture) { $architecture = $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -ne 'AMD64') {
        throw 'Automatic runtime setup is available for Windows x64.'
    }

    $runtime = [IO.Directory]::CreateDirectory($runtimeRoot)
    if ($runtime.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'The .runtime directory must belong to this copy of StudyPath.'
    }
    $lockPath = Join-Path $runtime.FullName '.node-setup.lock'
    try {
        $lock = [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    } catch [IO.IOException] {
        throw 'StudyPath is already preparing its local runtime in this folder.'
    }

    try {
        if (Test-PortableNode $nodeDirectory) { return }
        $staging = [IO.Directory]::CreateDirectory((Join-Path $runtime.FullName ('node-download-' + [guid]::NewGuid())))
        try {
            $archive = Join-Path $staging.FullName 'node.zip'
            $archiveUrl = "https://nodejs.org/dist/v$nodeVersion/$packageName.zip"
            Write-Host 'Downloading Node.js 24.23.0 for StudyPath (first launch)...'
            & (Join-Path $windowsTools 'curl.exe') --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 20 --max-time 300 --output $archive $archiveUrl
            if ($LASTEXITCODE -ne 0) { throw 'Could not download Node.js. Check the internet connection and try again.' }
            if ((Get-ArchiveHash $archive) -ne $archiveHash) {
                throw 'The Node.js download failed the SHA-256 check. Run StudyPath again to retry.'
            }

            Write-Host 'Preparing the local Node.js runtime...'
            & (Join-Path $windowsTools 'tar.exe') -xf $archive -C $staging.FullName
            if ($LASTEXITCODE -ne 0) { throw 'Could not extract the Node.js archive.' }
            $extracted = Join-Path $staging.FullName $packageName
            if (-not (Test-PortableNode $extracted)) { throw 'The extracted Node.js runtime is incomplete or unusable.' }

            if (Test-Path -LiteralPath $nodeDirectory) {
                $backup = Join-Path $runtime.FullName ('node-incomplete-' + [guid]::NewGuid())
                [IO.Directory]::Move($nodeDirectory, $backup)
            }
            [IO.Directory]::Move($extracted, $nodeDirectory)
        } finally {
            $resolvedStaging = (Resolve-Path -LiteralPath $staging.FullName).ProviderPath
            if ((Split-Path -Parent $resolvedStaging) -eq $runtime.FullName) {
                Remove-Item -LiteralPath $resolvedStaging -Recurse -Force
            }
        }
    } finally {
        $lock.Dispose()
    }
}

try {
    $node = Join-Path $nodeDirectory 'node.exe'
    if (-not (Test-PortableNode $nodeDirectory)) {
        $installedNode = Get-Command node.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        $installedNpm = Get-Command npm.cmd -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($installedNode -and $installedNpm -and (Test-NodeVersion $installedNode.Source)) {
            $node = $installedNode.Source
        } else {
            Install-PortableNode
        }
    }

    # Keep the selected Node.js and its npm visible to the existing Python launcher.
    $env:Path = (Split-Path -Parent $node) + ';' + $env:Path
    & $node (Join-Path $PSScriptRoot 'bootstrap_python.mjs') @args
    exit $LASTEXITCODE
} catch {
    [Console]::Error.WriteLine("Could not start StudyPath. $($_.Exception.Message)")
    exit 1
}
