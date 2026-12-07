# Installe et démarre les moteurs de Néo Trading (à lancer après le redémarrage qui suit l'installation de Docker).
# Usage, depuis le dossier Jarvis :  powershell -ExecutionPolicy Bypass -File trading-moteurs\installer.ps1
$ErrorActionPreference = "Stop"
$ici = Split-Path -Parent $MyInvocation.MyCommand.Path
$env_fichier = Join-Path (Split-Path -Parent $ici) ".env"

# 1. Docker doit être démarré
docker info --format "{{.ServerVersion}}" *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker Desktop n'est pas démarré : lance-le, attends la baleine verte, puis relance ce script." -ForegroundColor Yellow
    exit 1
}

# 2. Identifiants de l'API Freqtrade, générés une fois et rangés dans .env (jamais dans Git)
function Get-Secret { -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ }) }
$contenu = if (Test-Path $env_fichier) { Get-Content $env_fichier -Raw } else { "" }
$ajouts = @()
if ($contenu -notmatch "(?m)^FREQTRADE_API_USER=") { $ajouts += "FREQTRADE_API_USER=neo" }
if ($contenu -notmatch "(?m)^FREQTRADE_API_PASS=") { $ajouts += "FREQTRADE_API_PASS=$(Get-Secret)" }
if ($contenu -notmatch "(?m)^FREQTRADE_JWT_SECRET=") { $ajouts += "FREQTRADE_JWT_SECRET=$(Get-Secret)" }
if ($ajouts.Count) {
    Add-Content -Path $env_fichier -Value ("`n# Néo Trading : API de Freqtrade (générés par installer.ps1)`n" + ($ajouts -join "`n")) -Encoding utf8
    Write-Host "Identifiants Freqtrade ajoutés à .env"
}

# 3. Freqtrade (dry-run : argent fictif, prix réels de Binance)
New-Item -ItemType Directory -Force (Join-Path $ici "freqtrade\logs") | Out-Null
Push-Location $ici
docker compose --env-file $env_fichier up -d
Pop-Location
Write-Host "Freqtrade démarré sur http://127.0.0.1:8080 (dry-run)" -ForegroundColor Green

# 4. LEAN : l'image du moteur de backtest de QuantConnect
docker pull quantconnect/lean:latest
Write-Host "Image LEAN téléchargée" -ForegroundColor Green

# 5. Hummingbot : son API officielle a son propre assistant d'installation (base de données, broker MQTT, mots de passe)
$hb = Join-Path $ici "hummingbot-api"
if (-not (Test-Path $hb)) { git clone --depth 1 https://github.com/hummingbot/hummingbot-api $hb }
Write-Host ""
Write-Host "Dernière étape, Hummingbot : dans un terminal Git Bash, lance :" -ForegroundColor Cyan
Write-Host "    cd `"$hb`" && ./setup.sh && docker compose up -d"
Write-Host "puis ajoute dans .env : HUMMINGBOT_API_USER=... et HUMMINGBOT_API_PASS=... (ceux choisis pendant setup.sh)."
Write-Host "Redémarre Néo : les voyants des moteurs passent au vert dans Néo Trading."
