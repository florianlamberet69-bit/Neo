# Installe Néo sur un NOUVEAU PC à partir d'une sauvegarde faite avec sauvegarder.ps1.
# 1. Décompresse Neo-sauvegarde-<date>.zip (clic droit → Extraire tout)
# 2. Dans le dossier extrait : clic droit sur installer-neo.ps1 → « Exécuter avec PowerShell »
#    ou :  powershell -ExecutionPolicy Bypass -File installer-neo.ps1
# Le script peut être relancé sans risque (après le redémarrage demandé par Docker par exemple).
param(
    [string]$Dossier = (Join-Path $HOME "Jarvis"),
    [switch]$Remplacer   # écrase data/ et .env déjà présents sur ce PC
)

$ErrorActionPreference = "Continue"
$sauvegarde = Split-Path -Parent $MyInvocation.MyCommand.Path
$DEPOT = "https://github.com/florianlamberet69-bit/Neo.git"

function Etape($texte) { Write-Host ""; Write-Host "== $texte" -ForegroundColor Cyan }
function Rafraichir-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Installer($id, $commande) {
    if (Get-Command $commande -ErrorAction SilentlyContinue) { Write-Host "  déjà installé : $id"; return }
    Write-Host "  installation : $id ..."
    winget install --id $id -e --source winget --accept-package-agreements --accept-source-agreements --silent
    Rafraichir-Path
}

# 1. Logiciels
Etape "Logiciels (Git, Python 3.15, Node, Docker Desktop)"
Installer "Git.Git" "git"
Installer "Python.Python.3.15" "py"
Installer "OpenJS.NodeJS.LTS" "node"
Installer "Docker.DockerDesktop" "docker"
Rafraichir-Path

# 2. Code depuis GitHub
Etape "Code de Néo depuis GitHub"
if (Test-Path (Join-Path $Dossier ".git")) {
    Push-Location $Dossier; git pull origin main; Pop-Location
} else {
    git clone $DEPOT $Dossier
}
if (-not (Test-Path (Join-Path $Dossier "main.py"))) {
    Write-Host "Le clonage a échoué (connexion à GitHub ?). Relance le script." -ForegroundColor Red
    exit 1
}
Push-Location $Dossier
git config core.autocrlf false
Pop-Location

# 3. Données privées et clés
Etape "Données (souvenirs, réglages...) et clés"
$src = Join-Path $sauvegarde "jarvis"
if (Test-Path $src) {
    foreach ($element in @("data", ".env")) {
        $de = Join-Path $src $element
        $vers = Join-Path $Dossier $element
        if (-not (Test-Path $de)) { continue }
        if ((Test-Path $vers) -and -not $Remplacer) {
            Write-Host "  $element existe déjà ici : gardé (relance avec -Remplacer pour l'écraser)" -ForegroundColor Yellow
        } else {
            if (Test-Path $vers) { Remove-Item -Recurse -Force $vers }
            Copy-Item -Recurse -Force $de $vers
            Write-Host "  + $element"
        }
    }
    $ft = Join-Path $src "trading-moteurs\freqtrade"
    if (Test-Path $ft) {
        Get-ChildItem $ft -Filter "*.sqlite*" | ForEach-Object {
            $vers = Join-Path $Dossier "trading-moteurs\freqtrade\$($_.Name)"
            if (-not (Test-Path $vers) -or $Remplacer) { Copy-Item -Force $_.FullName $vers; Write-Host "  + $($_.Name)" }
        }
    }
} else {
    Write-Host "  Pas de dossier « jarvis » à côté du script : Néo démarrera sans souvenirs ni clés." -ForegroundColor Yellow
}

# 4. Outils de l'avatar (hors dépôt)
$tmp = Join-Path $sauvegarde "temp"
if (Test-Path $tmp) {
    Etape "Outils de l'avatar"
    Get-ChildItem $tmp -Directory | ForEach-Object {
        $vers = Join-Path $env:TEMP $_.Name
        if (-not (Test-Path $vers)) { Copy-Item -Recurse $_.FullName $vers; Write-Host "  + $vers" }
        else { Write-Host "  déjà présent : $vers" }
    }
}

# 5. Bulle Python
Etape "Bulle Python (.venv) et paquets"
Push-Location $Dossier
if (-not (Test-Path ".venv\Scripts\python.exe")) { py -3.15 -m venv .venv }
& ".venv\Scripts\python.exe" -m pip install --upgrade pip
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
$pipOk = $LASTEXITCODE -eq 0
Pop-Location
if (-not $pipOk) {
    Write-Host "  pip a échoué. Si c'est un problème de réseau (IPv6), relance le script plus tard ou depuis un autre réseau." -ForegroundColor Red
}

# 6. Moteurs de trading (Docker)
Etape "Moteurs de Néo Trading (Docker)"
docker info --format "{{.ServerVersion}}" *> $null
if ($LASTEXITCODE -eq 0) {
    & powershell -ExecutionPolicy Bypass -File (Join-Path $Dossier "trading-moteurs\installer.ps1")
} else {
    Write-Host "  Docker n'est pas encore prêt. S'il vient d'être installé : REDÉMARRE le PC," -ForegroundColor Yellow
    Write-Host "  ouvre Docker Desktop (attends la baleine), puis relance ce script : il reprendra ici." -ForegroundColor Yellow
}

Etape "Terminé"
Write-Host "Pour lancer Néo :" -ForegroundColor Green
Write-Host "  cd $Dossier"
Write-Host "  .venv\Scripts\python.exe main.py interface"
