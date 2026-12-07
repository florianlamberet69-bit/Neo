# Passer Néo sur un nouveau PC

## Sur l'ancien PC

1. Enregistre et pousse tout sur GitHub : `git push origin main`.
2. Fais la sauvegarde, depuis le dossier Jarvis :
   ```
   powershell -ExecutionPolicy Bypass -File sauvegarder.ps1 -Destination E:\
   ```
   (`E:\` = ta clé USB ; sans `-Destination`, elle va dans `D:\Sauvegardes-Neo`).
3. Tu obtiens `Neo-sauvegarde-<date>.zip`. **Il contient tes clés API** : ne le partage pas
   et ne le mets jamais sur GitHub.

Contenu : `data/` (souvenirs, conversations, fiches, agenda, réglages, trading), `.env` (clés),
historique Freqtrade, outils de l'avatar, et le script d'installation.

## Sur le nouveau PC

1. Copie le zip, clic droit → **Extraire tout**.
2. Dans le dossier extrait, lance :
   ```
   powershell -ExecutionPolicy Bypass -File installer-neo.ps1
   ```
   Il installe Git, Python 3.15, Node et Docker Desktop, clone Néo dans `~\Jarvis`,
   remet tes données et tes clés, recrée la bulle Python et installe les moteurs de trading.
3. Si Docker vient d'être installé : **redémarre**, ouvre Docker Desktop, puis relance le même
   script (il reprend où il en était, sans rien écraser).
4. Lance Néo : `cd ~\Jarvis` puis `.venv\Scripts\python.exe main.py interface`.

## À savoir

- Ce qui n'est pas commité et poussé sur GitHub n'est pas transféré.
- Les images Docker (Freqtrade, LEAN) ne sont pas copiées : elles se retéléchargent.
- Le micro et le haut-parleur peuvent avoir d'autres noms sur le nouveau PC : vérifie le son au premier essai.
- `installer-neo.ps1 -Remplacer` écrase `data/` et `.env` s'ils existent déjà sur le nouveau PC.
