$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$token = (Get-Content -Raw -LiteralPath (Join-Path $root '.local/access.json') | ConvertFrom-Json).FINOPS_REVIEWER_TOKEN
if (-not $token) { throw 'No configured reviewer credential.' }
Set-Clipboard -Value $token
Write-Host 'Reviewer token copied. Paste it into the studio.'
