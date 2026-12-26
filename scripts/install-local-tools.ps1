$ErrorActionPreference = 'Stop'

$toolsDirectory = Join-Path $PSScriptRoot '..\.tools'
New-Item -ItemType Directory -Path $toolsDirectory -Force | Out-Null

$kindPath = Join-Path $toolsDirectory 'kind.exe'
$helmPath = Join-Path $toolsDirectory 'helm.exe'
$helmArchive = Join-Path $toolsDirectory 'helm-v3.17.3-windows-amd64.zip'

if (-not (Test-Path $kindPath)) {
    $kindDownload = Join-Path $toolsDirectory 'kind.download'
    Invoke-WebRequest 'https://github.com/kubernetes-sigs/kind/releases/download/v0.30.0/kind-windows-amd64' -OutFile $kindDownload
    Move-Item -LiteralPath $kindDownload -Destination $kindPath
}

if (-not (Test-Path $helmPath)) {
    Invoke-WebRequest 'https://get.helm.sh/helm-v3.17.3-windows-amd64.zip' -OutFile $helmArchive
    Expand-Archive -LiteralPath $helmArchive -DestinationPath $toolsDirectory -Force
    Move-Item -LiteralPath (Join-Path $toolsDirectory 'windows-amd64\helm.exe') -Destination $helmPath
}

$env:PATH = "$toolsDirectory;$env:PATH"
& $kindPath version
& $helmPath version --short

Write-Host "Tools installed in $toolsDirectory"
Write-Host 'In a new terminal, run $env:PATH = "$PWD\.tools;$env:PATH" from the repository root.'
