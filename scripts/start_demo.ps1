# Demarre la demo sous Windows sans Docker : Qdrant, API, interface.
#   powershell -ExecutionPolicy Bypass -File scripts\start_demo.ps1
# Qdrant est attendu dans %USERPROFILE%\bankmind-tools\qdrant (voir docs\GUIDE_EQUIPE.md).
# Un service deja demarre n'est pas relance. Fermer les fenetres ouvertes arrete la demo.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$qdrant = Join-Path $env:USERPROFILE "bankmind-tools\qdrant"

function Test-Port($port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
}

if (-not (Test-Port 6333)) {
    $env:QDRANT__SERVICE__HOST = "127.0.0.1"
    $env:QDRANT__TELEMETRY_DISABLED = "true"
    Start-Process -FilePath "$qdrant\qdrant.exe" -WorkingDirectory $qdrant -WindowStyle Minimized
}
if (-not (Test-Port 8000)) {
    $env:PYTHONUTF8 = "1"
    $env:HF_HUB_OFFLINE = "1"  # modeles deja telecharges : pas besoin du reseau
    Start-Process -FilePath "$root\.venv\Scripts\python.exe" -WorkingDirectory $root -WindowStyle Minimized `
        -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000"
}
if (-not (Test-Port 3000)) {
    Start-Process -FilePath "cmd.exe" -ArgumentList "/k npm run dev" -WorkingDirectory "$root\frontend" -WindowStyle Minimized
}

Write-Host "Chargement des modeles (jusqu'a quelques minutes)..."
$health = $null
for ($i = 0; $i -lt 100 -and -not $health; $i++) {
    Start-Sleep -Seconds 3
    try { $health = Invoke-RestMethod "http://127.0.0.1:8000/health" -TimeoutSec 5 } catch {}
}
if (-not $health) { Write-Host "ECHEC : l'API ne repond pas, voir sa fenetre."; exit 1 }
Write-Host "API $($health.status) : $($health.indexed_points) points, $($health.bm25_chunks) chunks."

# une premiere recherche pour que la demo ne paie pas le demarrage a froid
$body = @{ query = "ratio de liquidite"; mode = "hybrid" } | ConvertTo-Json
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/search" -Method Post -ContentType "application/json" -Body $body | Out-Null
for ($i = 0; $i -lt 40 -and -not (Test-Port 3000); $i++) { Start-Sleep -Seconds 2 }
Write-Host "Pret : http://localhost:3000"
Start-Process "http://localhost:3000"
