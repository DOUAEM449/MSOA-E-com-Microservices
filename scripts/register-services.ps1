param(
    [string]$GatewayUrl = "http://127.0.0.1:8080"
)

$ErrorActionPreference = "Stop"

$services = [ordered]@{
    "auth-service"             = "http://127.0.0.1:8081"
    "catalog-service"          = "http://127.0.0.1:8082"
    "inventory-service"        = "http://127.0.0.1:8083"
    "orders-service"           = "http://127.0.0.1:8084"
    "payments-service"         = "http://127.0.0.1:8085"
    "shipping-service"         = "http://127.0.0.1:8086"
    "events-analytics-service" = "http://127.0.0.1:8087"
    "dashboard-service" = "http://127.0.0.1:8088"
    "analytics-service"        = "http://127.0.0.1:8087"   # HTTP activity (Lab 5 Problem 3)
}

$headers = @{}
if ($env:REGISTRY_TOKEN) { $headers["X-Registry-Token"] = $env:REGISTRY_TOKEN }

$endpoint = "$($GatewayUrl.TrimEnd('/'))/registry/register"
foreach ($service in $services.GetEnumerator()) {
    $envKey = $service.Key.ToUpperInvariant().Replace('-', '_') + '_URL'
    $address = [Environment]::GetEnvironmentVariable($envKey)
    if (-not $address) {
        $address = $service.Value
    }

    $body = @{ name = $service.Key; address = $address.TrimEnd('/') } | ConvertTo-Json -Compress
    Invoke-RestMethod -Uri $endpoint -Method Post -Headers $headers -ContentType "application/json" -Body $body
}
