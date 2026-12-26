param([switch]$Witness)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = Split-Path $PSScriptRoot -Parent
$helm = Join-Path $root '.tools\helm.exe'
$kubectl = (Get-Command kubectl -ErrorAction Stop).Source
& (Join-Path $PSScriptRoot 'run-milestone1.ps1') -Witness:$Witness
$kubeconfig = Join-Path $root '.local\kubeconfig'
$context = 'kind-finops'
$release = 'demo-app'
if ($Witness) {
    $kubeconfig = Join-Path $root '.local\witness.kubeconfig'
    $context = 'kind-witness'
    $release = 'witness-app'
}
if (-not (Test-Path $kubeconfig)) { throw 'Run scripts/run-milestone1.ps1 first.' }

function Invoke-Native {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed with exit code $LASTEXITCODE." }
}

# Keep Helm's writable state inside the repository.
$env:HELM_CONFIG_HOME = Join-Path $root '.local\helm\config'
$env:HELM_CACHE_HOME = Join-Path $root '.local\helm\cache'
$env:HELM_DATA_HOME = Join-Path $root '.local\helm\data'
Invoke-Native $helm @('repo', 'add', 'prometheus-community', 'https://prometheus-community.github.io/helm-charts', '--force-update')
Invoke-Native $helm @('repo', 'update', 'prometheus-community')
Invoke-Native $helm @('upgrade', '--install', 'monitoring', 'prometheus-community/kube-prometheus-stack', '--version', '94.5.0', '--namespace', 'monitoring', '--create-namespace', '--kubeconfig', $kubeconfig, '--kube-context', $context, '-f', (Join-Path $root 'monitoring\values.yaml'), '--wait', '--timeout', '10m')

# Preserve the exact image tag deployed by Milestone 1.
$image = & $kubectl --kubeconfig $kubeconfig --context $context -n demo get deployment $release -o 'jsonpath={.spec.template.spec.containers[0].image}'
if ($LASTEXITCODE -ne 0 -or -not $image) { throw 'Cannot find the Milestone 1 deployment.' }
$separator = $image.LastIndexOf(':')
$repository = $image.Substring(0, $separator)
$tag = $image.Substring($separator + 1)
Invoke-Native $helm @('upgrade', $release, '--reset-then-reuse-values', (Join-Path $root 'charts\demo-app'), '--namespace', 'demo', '--kubeconfig', $kubeconfig, '--kube-context', $context, '--set-string', "image.repository=$repository", '--set-string', "image.tag=$tag", '--set', 'monitoring.enabled=true', '--wait', '--timeout', '5m')
Invoke-Native $kubectl @('--kubeconfig', $kubeconfig, '--context', $context, '-n', 'demo', 'get', 'servicemonitor', $release)

$check = @'
import json
import time
from urllib.request import urlopen
base = "http://" + __import__("sys").argv[1]
for path in ("/healthz", "/work?iterations=20000"):
    urlopen(base + path, timeout=10).read()
data = urlopen(base + "/metrics", timeout=10).read().decode()
assert 'demo_http_requests_total{method="GET",route="/work",status="200"}' in data
assert any(line.startswith('demo_http_request_duration_seconds_bucket{') and 'route="/work"' in line for line in data.splitlines())
target_url = "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090/api/v1/targets"
for attempt in range(12):
    targets = json.load(urlopen(target_url, timeout=10))["data"]["activeTargets"]
    if any(target["labels"].get("service") == __import__("sys").argv[1] and target["health"] == "up" for target in targets):
        break
    time.sleep(5)
else:
    raise AssertionError("Prometheus target is not up")
print("Application metrics verified")
'@
$check | & $kubectl --kubeconfig $kubeconfig --context $context -n demo exec -i "deployment/$release" -- python - $release
if ($LASTEXITCODE -ne 0) { throw 'Application metrics verification failed.' }
Write-Host 'Milestone 2 installed. Check Prometheus targets and Grafana dashboards before relying on measurements.'
