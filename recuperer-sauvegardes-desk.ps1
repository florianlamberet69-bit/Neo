# Rapatrie sur ce PC les sauvegardes quotidiennes du desk de trading (faites chaque jour sur le serveur, 30 jours gardés)
# et l'archive complète des opérations (utile pour les impôts).
# Usage, depuis le dossier Jarvis :
#   powershell -ExecutionPolicy Bypass -File recuperer-sauvegardes-desk.ps1
#   powershell -ExecutionPolicy Bypass -File recuperer-sauvegardes-desk.ps1 -Destination E:\Desk
param([string]$Serveur = "root@5.222.81.32", [string]$Destination = "D:\Sauvegardes-Neo\desk")

New-Item -ItemType Directory -Force $Destination | Out-Null
Write-Host "Récupération depuis $Serveur ..." -ForegroundColor Cyan
scp -q -r "${Serveur}:/opt/neo/data/sauvegardes/*" "$Destination\"
scp -q "${Serveur}:/opt/neo/data/desk_operations.jsonl" "$Destination\"
Write-Host "Fait : $Destination" -ForegroundColor Green
Get-ChildItem $Destination | Sort-Object LastWriteTime -Descending | Select-Object -First 5 Name, Length, LastWriteTime
