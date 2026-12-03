# Premier lancement local (RUN.md, etapes 5.1 a 5.5) : bases, tables, services, donnees de demo.
# Prerequis : .venv installe, fichiers .env en place, `docker compose up -d postgres postgres-ai` healthy.
# Usage (depuis la racine) : powershell -ExecutionPolicy Bypass -File .\scripts\premier_lancement.ps1
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Alembic = Join-Path $Root ".venv\Scripts\alembic.exe"

function Etape($titre) { Write-Host "`n=== $titre ===" -ForegroundColor Cyan }
function Lancer($dossier, $script) {
    Push-Location (Join-Path $Root $dossier)
    & $Py $script
    if ($LASTEXITCODE -ne 0) { Write-Host "ECHEC : $dossier\$script (code $LASTEXITCODE)" -ForegroundColor Red }
    Pop-Location
}

Etape "5.1 Creation des bases"
& $Py (Join-Path $Root "scripts\create_databases.py")

Etape "5.2 Migrations Alembic (auth)"
Push-Location (Join-Path $Root "services\auth"); & $Alembic upgrade head; Pop-Location

Etape "5.3 Demarrage du backend + admin initial"
& (Join-Path $Root "scripts\dev.ps1") -Seed

Etape "Attente des services (creation des tables)"
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
    try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:8002/docs"; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch {}
    Start-Sleep -Seconds 3
}
if (-not $ok) { Write-Host "catalog (8002) ne repond pas : verifier sa fenetre." -ForegroundColor Red }
Start-Sleep -Seconds 5

Etape "5.4 Catalogue de demo"
foreach ($s in "seed_catalog.py", "add_translation_columns.py", "add_places_totales.py", "seed_translations.py",
               "seed_photos.py", "seed_catalogue_demo.py", "seed_photos_demo.py", "seed_offres_voyage_demo.py",
               "add_tags_ia_columns.py", "pre_etiqueter.py", "importer_propositions.py") {
    Write-Host "-- $s"
    Lancer "services\catalog" "scripts\$s"
}

Etape "5.5 Codes promo"
Lancer "services\booking" "scripts\seed_promos.py"

Etape "Meteo du moteur IA (rapide)"
Lancer "services\ai" "scripts\rafraichir_meteo.py"

Etape "Sante des services"
try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 20 "http://127.0.0.1:8000/health").Content } catch { Write-Host "gateway /health injoignable" -ForegroundColor Red }
Write-Host "`nPREMIER LANCEMENT TERMINE" -ForegroundColor Green
