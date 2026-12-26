param([switch]$Witness)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$projectRoot = Split-Path $PSScriptRoot -Parent
$kind = Join-Path $projectRoot '.tools\kind.exe'
$helm = Join-Path $projectRoot '.tools\helm.exe'
$kubectl = (Get-Command kubectl -ErrorAction Stop).Source
$docker = (Get-Command docker -ErrorAction Stop).Source

function Invoke-Native {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed with exit code $LASTEXITCODE. See the command output above."
    }
}

foreach ($tool in @($kind, $helm)) {
    if (-not (Test-Path -LiteralPath $tool)) {
        throw "Missing tool: $tool. Run scripts/install-local-tools.ps1 first."
    }
}

$clusterName = 'finops'
$release = 'demo-app'
$repository = 'finops-demo'
if ($Witness) {
    $clusterName = 'witness'
    $release = 'witness-app'
    $repository = 'witness-app'
}
$context = "kind-$clusterName"
$localDirectory = Join-Path $projectRoot '.local'
New-Item -ItemType Directory -Path $localDirectory -Force | Out-Null
Write-Host 'Validating the application chart.'
Invoke-Native $helm @('lint', (Join-Path $projectRoot 'charts\demo-app'))

# A fresh tag makes Kubernetes start the image from this build on every run.
$imageTag = 'local-' + [Guid]::NewGuid().ToString('N')
$image = $repository + ':' + $imageTag
Write-Host "Building $image."
$previousBuildxConfig = $env:BUILDX_CONFIG
try {
    if (-not $previousBuildxConfig) {
        $env:BUILDX_CONFIG = Join-Path $localDirectory 'buildx'
        New-Item -ItemType Directory -Force -Path $env:BUILDX_CONFIG | Out-Null
    }
    Invoke-Native $docker @('build', '-t', $image, '-t', "${repository}:dev", (Join-Path $projectRoot 'apps\demo-api'))
} finally {
    $env:BUILDX_CONFIG = $previousBuildxConfig
}

# Use a project-specific kubeconfig so other cluster contexts stay independent.
$kubeconfig = Join-Path $localDirectory 'kubeconfig'
if ($Witness) { $kubeconfig = Join-Path $localDirectory 'witness.kubeconfig' }
$clusters = & $kind get clusters
if ($LASTEXITCODE -ne 0) { throw 'Could not list kind clusters.' }
if (@($clusters) -contains $clusterName) {
    Invoke-Native $kind @('export', 'kubeconfig', '--name', $clusterName, '--kubeconfig', $kubeconfig)
} else {
    Invoke-Native $kind @('create', 'cluster', '--name', $clusterName, '--config', (Join-Path $projectRoot 'kind\cluster.yaml'), '--kubeconfig', $kubeconfig, '--wait', '120s')
}

Write-Host "Loading $image into $clusterName."
Invoke-Native $kind @('load', 'docker-image', $image, '--name', $clusterName)

Write-Host 'Deploying the application and waiting for a ready pod.'
Invoke-Native $helm @('upgrade', '--install', $release, '--reset-then-reuse-values', (Join-Path $projectRoot 'charts\demo-app'), '--namespace', 'demo', '--create-namespace', '--kubeconfig', $kubeconfig, '--kube-context', $context, '--set-string', "image.repository=$repository,image.tag=$imageTag", '--wait', '--timeout', '120s')
$clusterArguments = @('--kubeconfig', $kubeconfig, '--context', $context, '-n', 'demo')
Invoke-Native $kubectl ($clusterArguments + @('rollout', 'status', "deployment/$release", '--timeout=120s'))

Write-Host 'Checking health, computation, and input validation through the Service.'
$smokeTest = @'
import json
import sys
from urllib.error import HTTPError
from urllib.request import urlopen

base = "http://" + sys.argv[1]
with urlopen(base + "/healthz", timeout=10) as response:
    health = json.load(response)
assert health == {"status": "ok"}, health
with urlopen(base + "/work?iterations=20000", timeout=10) as response:
    work = json.load(response)
expected = sum(number * number for number in range(20000)) % 1000000007
assert work == {"iterations": 20000, "result": expected}, work
try:
    urlopen(base + "/work?iterations=500001", timeout=10)
except HTTPError as error:
    assert error.code == 422, error.code
else:
    raise AssertionError("Out-of-range input was accepted")
print(json.dumps({"health": health, "work": work, "invalid_input_status": 422}))
'@
$smokeTest | & $kubectl @clusterArguments exec -i "deployment/$release" -- python - $release
if ($LASTEXITCODE -ne 0) { throw 'Service endpoint verification failed.' }
Invoke-Native $kubectl ($clusterArguments + @('get', 'pods', '-o', 'wide'))
Write-Host 'CPU and memory requests from the deployed pod template.'
Invoke-Native $kubectl ($clusterArguments + @('get', 'deployment', $release, '-o', 'jsonpath={.spec.template.spec.containers[0].resources.requests}'))
Write-Host ''
Invoke-Native $kubectl ($clusterArguments + @('describe', 'pod', '-l', "app.kubernetes.io/instance=$release"))
Write-Host "Milestone 1 passed. $release is running in the $clusterName cluster."
