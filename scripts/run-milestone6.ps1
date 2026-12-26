param(
    [switch]$Witness,
    [string]$RepositoryUrl,
    [string]$ImageRepository,
    [string]$ImageTag,
    [string]$GitRevision = 'main',
    [string]$ReleaseName,
    [switch]$SkipInstall
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = Split-Path $PSScriptRoot -Parent
$helm = Join-Path $root '.tools\helm.exe'
$kubectl = (Get-Command kubectl -ErrorAction Stop).Source
$config = Join-Path $root '.local\kubeconfig'
$context = 'kind-finops'
if ($Witness) { $config = Join-Path $root '.local\witness.kubeconfig'; $context = 'kind-witness' }
if (-not $ReleaseName) { $ReleaseName = if ($Witness) { 'witness-app' } else { 'demo-app' } }
if (-not (Test-Path $config)) { throw 'Cluster kubeconfig missing.' }
if ($RepositoryUrl) {
    if ($RepositoryUrl -notmatch '^(https://|git@)[a-zA-Z0-9._:/@-]+$') { throw 'Provide an HTTPS or SSH Git repository URL.' }
    if ($ImageRepository -notmatch '^[a-z0-9][a-z0-9./:_-]+$') { throw 'ImageRepository must name the published registry repository.' }
    if ($ImageTag -notmatch '^[a-f0-9]{40}$') { throw 'ImageTag must be the full 40-character published Git commit SHA.' }
    if ($ReleaseName -notmatch '^[a-z0-9][a-z0-9-]*$') { throw 'Invalid release name.' }
    if ($GitRevision -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._/-]*$') { throw 'Invalid Git revision.' }
}
if (-not $SkipInstall) {
    $env:HELM_CONFIG_HOME = Join-Path $root '.local\helm\config'
    $env:HELM_CACHE_HOME = Join-Path $root '.local\helm\cache'
    $env:HELM_DATA_HOME = Join-Path $root '.local\helm\data'
    & $helm repo add argo https://argoproj.github.io/argo-helm --force-update
    if ($LASTEXITCODE -ne 0) { throw 'Argo Helm repository setup failed.' }
    & $helm repo update argo
    if ($LASTEXITCODE -ne 0) { throw 'Argo Helm repository update failed.' }
    & $helm upgrade --install argocd argo/argo-cd --version 10.20.4 -n argocd --create-namespace --kubeconfig $config --kube-context $context --wait --timeout 10m
    if ($LASTEXITCODE -ne 0) { throw 'Argo CD installation failed.' }
}
if ($RepositoryUrl) {
    foreach ($file in @('project.yaml', 'application.yaml')) {
        $manifest = (Get-Content (Join-Path $root "gitops\$file") -Raw).Replace('REPLACE_WITH_GIT_REPOSITORY_URL', $RepositoryUrl).Replace('REPLACE_WITH_IMAGE_REPOSITORY', $ImageRepository).Replace('REPLACE_WITH_IMAGE_TAG', $ImageTag).Replace('REPLACE_WITH_GIT_REVISION', $GitRevision).Replace('REPLACE_WITH_RELEASE_NAME', $ReleaseName)
        $destination = Join-Path $root ".local\argocd-$file"
        Set-Content -LiteralPath $destination -Value $manifest
        & $kubectl --kubeconfig $config --context $context apply -f $destination
        if ($LASTEXITCODE -ne 0) { throw "Argo CD $file creation failed." }
    }
    Write-Host 'Scoped Argo CD project and manual-sync Application created. Configure repository/image access and review the diff before syncing.'
} else {
    Write-Host 'Argo CD is available. Supply RepositoryUrl, ImageRepository, and the published SHA ImageTag to connect the application.'
}
