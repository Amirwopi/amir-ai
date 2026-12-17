$ErrorActionPreference = 'Stop'

# Read-only diagnostics. This script never starts llama-server and never downloads models.
$baseUrl = if ($env:LLM_BASE_URL) { $env:LLM_BASE_URL.TrimEnd('/') } else { 'http://127.0.0.1:8080/v1' }
$healthUrl = "$baseUrl/health"
$modelsUrl = "$baseUrl/models"

$result = [ordered]@{
    component = 'llama-server'
    base_url = $baseUrl
    status = 'unavailable'
    health = $null
    models = @()
    error = $null
}

try {
    $health = Invoke-WebRequest -Uri $healthUrl -Method Get -TimeoutSec 10 -SkipHttpErrorCheck
    $result.health = $health.StatusCode
    if ($health.StatusCode -eq 503) {
        $result.status = 'loading'
    } elseif ($health.StatusCode -eq 200) {
        $result.status = 'ready'
    }

    if ($health.StatusCode -eq 200) {
        $modelsResponse = Invoke-RestMethod -Uri $modelsUrl -Method Get -TimeoutSec 10
        $result.models = @($modelsResponse.data | ForEach-Object {
            [ordered]@{
                id = $_.id
                context = $_.meta.n_ctx
                parameters = $_.meta.n_params
                quantization = $_.meta.ftype
                capabilities = @($_.capabilities)
            }
        })
    }
} catch {
    $result.error = $_.Exception.Message
}

$result | ConvertTo-Json -Depth 8
if ($result.status -ne 'ready') { exit 1 }
