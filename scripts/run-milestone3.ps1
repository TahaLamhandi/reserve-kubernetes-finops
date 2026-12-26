param([switch]$Witness)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$helm = Join-Path $root '.tools\helm.exe'
$kubectl = (Get-Command kubectl -ErrorAction Stop).Source
$config = Join-Path $root '.local\kubeconfig'
$context = 'kind-finops'
$release = 'demo-app'
if ($Witness) {
    $config = Join-Path $root '.local\witness.kubeconfig'
    $context = 'kind-witness'
    $release = 'witness-app'
}
if (-not (Test-Path $config)) { throw 'Run Milestone 2 first.' }
$env:HELM_CONFIG_HOME = Join-Path $root '.local\helm\config'
$env:HELM_CACHE_HOME = Join-Path $root '.local\helm\cache'
$env:HELM_DATA_HOME = Join-Path $root '.local\helm\data'
function Run([string]$exe, [string[]]$argList) {
    & $exe @argList
    if ($LASTEXITCODE -ne 0) { throw "$exe failed with exit code $LASTEXITCODE" }
}
Run $helm @('repo','add','metrics-server','https://kubernetes-sigs.github.io/metrics-server/','--force-update')
Run $helm @('repo','add','autoscalers','https://kubernetes.github.io/autoscaler','--force-update')
Run $helm @('repo','add','opencost','https://opencost.github.io/opencost-helm-chart/','--force-update')
Run $helm @('repo','update')
$base = @('--kubeconfig',$config,'--kube-context',$context)
$kubectlBase = @('--kubeconfig',$config,'--context',$context)
Run $helm (@('upgrade','--install','metrics-server','metrics-server/metrics-server','--version','3.14.0','-n','kube-system','-f',(Join-Path $root 'monitoring\metrics-server-values.yaml'),'--wait','--timeout','5m') + $base)
Run $helm (@('upgrade','--install','vpa','autoscalers/vertical-pod-autoscaler','--version','0.17.0','-n','kube-system','--wait','--timeout','5m') + $base)
$clusterId = if ($Witness) { 'kind-witness' } else { 'kind-finops' }
Run $helm (@('upgrade','--install','opencost','opencost/opencost','--version','2.5.34','-n','opencost','--create-namespace','-f',(Join-Path $root 'monitoring\opencost-values.yaml'),'--set-string',"opencost.exporter.defaultClusterId=$clusterId",'--wait','--timeout','10m') + $base)
$image = & $kubectl @kubectlBase -n demo get deployment $release -o 'jsonpath={.spec.template.spec.containers[0].image}'
if ($LASTEXITCODE -ne 0 -or -not $image) { throw 'Demo deployment missing.' }
$separator = $image.LastIndexOf(':')
Run $helm (@('upgrade',$release,'--reset-then-reuse-values',(Join-Path $root 'charts\demo-app'),'-n','demo','--set-string',"image.repository=$($image.Substring(0,$separator))",'--set-string',"image.tag=$($image.Substring($separator+1))",'--set','monitoring.enabled=true','--set','vpa.enabled=true','--wait') + $base)
Run $kubectl ($kubectlBase + @('-n','demo','get','vpa',$release))
Run $kubectl ($kubectlBase + @('-n','demo','top','pods'))
Write-Host 'Sizing and cost services installed. VPA is recommendation-only.'
