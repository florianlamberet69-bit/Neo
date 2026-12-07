# Sauvegarde tout ce qui n'est PAS dans Git pour pouvoir réinstaller Néo sur un autre PC.
# Usage, depuis le dossier Jarvis :
#   powershell -ExecutionPolicy Bypass -File sauvegarder.ps1
#   powershell -ExecutionPolicy Bypass -File sauvegarder.ps1 -Destination E:\
# ATTENTION : l'archive contient tes clés (.env). Ne la mets jamais sur GitHub ni en partage public.
param([string]$Destination = "D:\Sauvegardes-Neo")

$ErrorActionPreference = "Stop"
$jarvis = Split-Path -Parent $MyInvocation.MyCommand.Path
$date = Get-Date -Format "yyyy-MM-dd_HH-mm"
$nom = "Neo-sauvegarde-$date"
$prepa = Join-Path $env:TEMP $nom

if (Test-Path $prepa) { Remove-Item -Recurse -Force $prepa }
New-Item -ItemType Directory -Force $prepa | Out-Null
New-Item -ItemType Directory -Force $Destination | Out-Null

function Copier($source, $cible) {
    if (Test-Path $source) {
        $parent = Split-Path -Parent $cible
        if ($parent) { New-Item -ItemType Directory -Force $parent | Out-Null }
        Copy-Item -Recurse -Force $source $cible
        Write-Host "  + $source"
    } else {
        Write-Host "  (absent) $source" -ForegroundColor DarkGray
    }
}

Write-Host "Préparation de la sauvegarde..." -ForegroundColor Cyan

# 1. Données privées de Néo : souvenirs, conversations, fiches, agenda, réglages, trading...
Copier (Join-Path $jarvis "data") (Join-Path $prepa "jarvis\data")
# 2. Les clés (Claude, Deepgram, ElevenLabs, Freqtrade)
Copier (Join-Path $jarvis ".env") (Join-Path $prepa "jarvis\.env")
# 3. Historique des ordres fictifs de Freqtrade
Get-ChildItem (Join-Path $jarvis "trading-moteurs\freqtrade") -Filter "*.sqlite*" -ErrorAction SilentlyContinue |
    ForEach-Object { Copier $_.FullName (Join-Path $prepa "jarvis\trading-moteurs\freqtrade\$($_.Name)") }
# 4. Outils de travail sur l'avatar (hors dépôt)
Copier (Join-Path $env:TEMP "outils-tete") (Join-Path $prepa "temp\outils-tete")
Copier (Join-Path $env:TEMP "banc-avatar") (Join-Path $prepa "temp\banc-avatar")
# 5. Le script d'installation, pour pouvoir tout lancer depuis l'archive sur le nouveau PC
Copier (Join-Path $jarvis "installer-neo.ps1") (Join-Path $prepa "installer-neo.ps1")
Copier (Join-Path $jarvis "MIGRATION.md") (Join-Path $prepa "MIGRATION.md")

# Rappel : ce qui n'est pas encore sur GitHub serait perdu
Push-Location $jarvis
$nonPousse = git log --oneline origin/main..HEAD 2>$null
$nonCommite = git status --porcelain 2>$null
Pop-Location

$zip = Join-Path $Destination "$nom.zip"
Write-Host "Compression..." -ForegroundColor Cyan
Compress-Archive -Path (Join-Path $prepa "*") -DestinationPath $zip -Force
Remove-Item -Recurse -Force $prepa

$taille = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "Sauvegarde prête : $zip ($taille Mo)" -ForegroundColor Green
Write-Host "Elle contient tes clés : garde-la pour toi (clé USB, disque perso)." -ForegroundColor Yellow
if ($nonCommite) { Write-Host "Attention : des changements ne sont pas enregistrés dans Git (ils ne seront PAS sur le nouveau PC)." -ForegroundColor Yellow }
if ($nonPousse)  { Write-Host "Attention : des commits ne sont pas encore poussés sur GitHub : fais « git push origin main » avant de changer de PC." -ForegroundColor Yellow }
