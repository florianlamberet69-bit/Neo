# L'appli Néo sur le PC : crée l'icône « Néo » sur le bureau et dans le menu Démarrer.
#   .\installer-appli.ps1              → bureau + menu Démarrer
#   .\installer-appli.ps1 -Demarrage   → en plus : Néo démarre (sans fenêtre) à l'ouverture de Windows
#   .\installer-appli.ps1 -Retirer     → enlève tous les raccourcis Néo
param(
    [switch]$Demarrage,
    [switch]$Retirer
)
$ErrorActionPreference = "Stop"
$depot = $PSScriptRoot
$pythonw = Join-Path $depot ".venv\Scripts\pythonw.exe"
$icone = Join-Path $depot "neo\web\icone.ico"
$shell = New-Object -ComObject WScript.Shell
$bureau = [Environment]::GetFolderPath("Desktop")
$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "Néo.lnk"
$demarrer = Join-Path ([Environment]::GetFolderPath("Startup")) "Néo (arrière-plan).lnk"
$surBureau = Join-Path $bureau "Néo.lnk"

if ($Retirer) {
    foreach ($r in @($surBureau, $menu, $demarrer)) { if (Test-Path $r) { Remove-Item $r; Write-Host "Retiré : $r" } }
    return
}
if (-not (Test-Path $pythonw)) { throw "Python du projet introuvable ($pythonw). Lance d'abord installer-neo.ps1." }

function Nouveau-Raccourci($chemin, $arguments, $description) {
    $r = $shell.CreateShortcut($chemin)
    $r.TargetPath = $pythonw
    $r.Arguments = $arguments
    $r.WorkingDirectory = $depot
    $r.IconLocation = "$icone,0"
    $r.Description = $description
    $r.Save()
    Write-Host "Créé : $chemin"
}

Nouveau-Raccourci $surBureau "main.py appli" "Ouvrir Néo"
Nouveau-Raccourci $menu "main.py appli" "Ouvrir Néo"
if ($Demarrage) {
    Nouveau-Raccourci $demarrer "main.py appli --fond" "Néo démarre avec Windows (sans fenêtre)"
}
Write-Host "C'est prêt : double-clique sur l'icône Néo. (Le bouton ⏻ en haut de la fenêtre arrête Néo.)"
