$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$config = Join-Path $root '.local/witness.kubeconfig'
$encoded = & kubectl --kubeconfig $config --context kind-witness -n monitoring get secret monitoring-grafana -o 'jsonpath={.data.admin-password}'
if ($LASTEXITCODE -ne 0 -or -not $encoded) { throw 'Grafana credentials are unavailable.' }
Set-Clipboard -Value ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded)))
Write-Host 'Grafana password copied. Sign in as admin on localhost:3000.'
