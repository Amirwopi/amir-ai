$ErrorActionPreference = 'Stop'

$baseUrl = if ($env:LLM_BASE_URL) { $env:LLM_BASE_URL.TrimEnd('/') } else { 'http://127.0.0.1:8080/v1' }
$healthUrl = "$baseUrl/health"
$modelsUrl = "$baseUrl/models"

try {
    $health = Invoke-RestMethod -Uri $healthUrl -Method Get -TimeoutSec 10
    Write-Host "Health: $($health.status)"
    $models = Invoke-RestMethod -Uri $modelsUrl -Method Get -TimeoutSec 10
    Write-Host 'Models:'
    $models.data | ForEach-Object { Write-Host " - $($_.id)" }
} catch {
    Write-Error "llama-server is not ready at $baseUrl. $($_.Exception.Message)"
    exit 1
}
