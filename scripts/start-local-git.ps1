param([string]$ContainerName = 'finops-git-server')
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = Split-Path $PSScriptRoot -Parent
$repositories = Join-Path $root '.local\gitops\repositories'
$bare = Join-Path $repositories 'finops.git'
if (-not (Test-Path -LiteralPath $bare)) {
    New-Item -ItemType Directory -Force -Path $repositories | Out-Null
    & git init --bare --initial-branch=main $bare
    if ($LASTEXITCODE -ne 0) { throw 'Local repository initialization failed.' }
}
& docker build -t finops-git-server:local (Join-Path $root 'gitops\git-server')
if ($LASTEXITCODE -ne 0) { throw 'Git server build failed.' }
$existing = & docker ps -a --filter "name=^/${ContainerName}$" --format '{{.Names}}'
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect local containers.' }
if ($existing) {
    $info = (& docker inspect $ContainerName | ConvertFrom-Json)[0]
    $mount = @($info.Mounts | Where-Object { $_.Destination -eq '/git' })
    if ($mount.Count -ne 1 -or $mount[0].Source.Replace('\','/').TrimEnd('/') -ine $repositories.Replace('\','/').TrimEnd('/')) {
        throw 'A container with this name points at another directory; choose another ContainerName.'
    }
    if (-not $info.State.Running) {
        & docker start $ContainerName
        if ($LASTEXITCODE -ne 0) { throw 'Git server restart failed.' }
    }
} else {
    & docker run -d --name $ContainerName --network kind -v "${repositories}:/git:ro" finops-git-server:local -c safe.directory=/git/finops.git daemon --reuseaddr --export-all --base-path=/git --listen=0.0.0.0 --port=9418 /git
    if ($LASTEXITCODE -ne 0) { throw 'Git server startup failed.' }
}
$networks = & docker inspect $ContainerName --format '{{json .NetworkSettings.Networks}}' | ConvertFrom-Json
$address = $networks.kind.IPAddress
if ($LASTEXITCODE -ne 0 -or -not $address) { throw 'Git server is not on the kind network.' }
Write-Host "Local repository: git://${address}/finops.git"
Write-Host 'The Git server is available only on the local Docker network; no host port is published.'
