# Met Néo en ligne (ou à jour) sur ton serveur, depuis ce PC.
#   Première fois (code + ta mémoire + tes clés) :
#       .\envoyer-vers-serveur.ps1 -Serveur root@203.0.113.10 -AvecDonnees
#   Ensuite, pour une mise à jour du code seulement :
#       .\envoyer-vers-serveur.ps1 -Serveur root@203.0.113.10
#   Les tests automatiques (dossier tests) sont lancés d'abord : s'ils échouent, rien n'est envoyé (-SansTests pour passer outre).
#   Options : -Domaine neo.mondomaine.fr (HTTPS public au lieu de Tailscale), -Trading (Docker + Freqtrade)
# Il faut une clé SSH déjà acceptée par le serveur (voir DEPLOIEMENT.md).
param(
    [Parameter(Mandatory = $true)][string]$Serveur,
    [switch]$AvecDonnees,
    [string]$Domaine = "",
    [switch]$Trading,
    [switch]$SansTests
)
$ErrorActionPreference = "Stop"
$depot = $PSScriptRoot
$travail = Join-Path $env:TEMP "neo-envoi"
$archive = Join-Path $env:TEMP "neo-envoi.tar.gz"

if ($Domaine -and $Domaine -notmatch '^[a-z0-9.-]+\.[a-z]{2,}$') { throw "Domaine invalide : $Domaine" }
foreach ($outil in "git", "ssh", "scp", "tar") {
    if (-not (Get-Command $outil -ErrorAction SilentlyContinue)) { throw "Outil introuvable : $outil" }
}

if (-not $SansTests) {
    Write-Host "=== Tests automatiques (rien n'est mis en ligne s'ils échouent) ==="
    Push-Location $depot
    $sortieTests = cmd /c ".venv\Scripts\python.exe -m unittest discover -s tests 2>&1"
    $codeTests = $LASTEXITCODE
    Pop-Location
    $sortieTests | Select-Object -Last 3 | ForEach-Object { Write-Host $_ }
    if ($codeTests -ne 0) {
        $sortieTests | ForEach-Object { Write-Host $_ }
        throw "Des tests échouent : rien n'est mis en ligne."
    }
}

Write-Host "=== Préparation du paquet ==="
if (Test-Path $travail) { Remove-Item $travail -Recurse -Force }
New-Item -ItemType Directory $travail | Out-Null
# Le code tel qu'il est enregistré dans Git (rien d'autre : pas de .venv, pas de fichiers de travail)
$code = Join-Path $env:TEMP "neo-code.tar"
git -C $depot archive --format=tar -o $code HEAD
tar -xf $code -C $travail
Remove-Item $code
if ($AvecDonnees) {
    Write-Host "Ajout de ta mémoire (data) et de tes clés (.env)…"
    $reponse = Read-Host "Après l'envoi, c'est le Néo en ligne qui gardera ta mémoire. Néo doit être ARRÊTÉ sur ce PC (bouton ⏻). Continuer ? (o/n)"
    if ($reponse -ne "o") { return }
    robocopy (Join-Path $depot "data") (Join-Path $travail "data") /E /NFL /NDL /NJH /NJS /XF *.log *.tmp appli_pc.json | Out-Null
    Copy-Item (Join-Path $depot ".env") (Join-Path $travail ".env")
    $freqtrade = Join-Path $depot "trading-moteurs\freqtrade"
    if ($Trading -and (Test-Path $freqtrade)) {
        robocopy $freqtrade (Join-Path $travail "trading-moteurs\freqtrade") /E /NFL /NDL /NJH /NJS /XD logs | Out-Null
    }
}
tar -czf $archive -C $travail .
Remove-Item $travail -Recurse -Force
Write-Host ("Paquet : {0:N1} Mo" -f ((Get-Item $archive).Length / 1MB))

Write-Host "=== Envoi vers $Serveur ==="
scp $archive "$($Serveur):/tmp/neo-envoi.tar.gz"
scp (Join-Path $depot "deploiement\installer-serveur.sh") "$($Serveur):/tmp/installer-serveur.sh"
Remove-Item $archive

Write-Host "=== Installation sur le serveur (quelques minutes la première fois) ==="
$variables = "DOMAINE='$Domaine' TRADING='$([int][bool]$Trading)'"
ssh -t $Serveur "$variables bash /tmp/installer-serveur.sh /tmp/neo-envoi.tar.gz"
if ($LASTEXITCODE -ne 0) { throw "L'installation a échoué (voir les messages ci-dessus)." }

Write-Host ""
Write-Host "Dernière étape : relier ce PC au Néo en ligne (pour tes fichiers et ton PC) :"
Write-Host "    .venv\Scripts\python.exe main.py relier https://<l'adresse affichée ci-dessus>"
