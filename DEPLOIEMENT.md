# Mettre Néo en ligne

Une fois en ligne, Néo tourne sur un petit serveur loué, 24 h/24 : ton téléphone et ta tablette lui parlent
même quand le PC est éteint, et Néo Trading ne s'arrête plus. Le PC garde ce que lui seul peut faire
(tes fichiers, piloter le PC) grâce à « l'agent PC », lancé avec l'icône Néo.

Ce qu'il faut : environ 30 minutes, une carte bancaire pour le serveur (environ 5 €/mois), et ce PC.

## 1. Une clé SSH (une seule fois)

C'est ce qui permet à ce PC d'entrer sur le serveur sans mot de passe. Dans PowerShell :

```powershell
ssh-keygen -t ed25519          # appuie sur Entrée à chaque question
type $env:USERPROFILE\.ssh\id_ed25519.pub
```

Copie la ligne affichée (elle commence par `ssh-ed25519`). Elle n'est pas secrète, tu peux la coller sur le site du loueur.

## 2. Louer le serveur

Conseil : **Hetzner Cloud** (hetzner.com/cloud), en Allemagne, tout près de chez toi.

- Type : **CX22** ou équivalent, avec **4 Go de mémoire** au minimum (Néo + Freqtrade).
- Système : **Ubuntu 24.04**.
- Clé SSH : colle la ligne de l'étape 1.
- Note l'**adresse IP** du serveur (ex. `203.0.113.10`).

Autres choix possibles : OVH VPS, Scaleway, etc. Il faut juste Ubuntu 24.04 ou Debian 12 et 4 Go.

Test : `ssh root@203.0.113.10` → réponds `yes` la première fois, puis tape `exit`.

## 3. Envoyer Néo

1. **Arrête Néo sur ce PC** (bouton ⏻ en haut de la fenêtre) : à partir de maintenant, c'est le Néo
   en ligne qui garde ta mémoire.
2. Dans PowerShell, dans le dossier `Jarvis` :

```powershell
.\envoyer-vers-serveur.ps1 -Serveur root@203.0.113.10 -AvecDonnees -Trading
```

Pendant l'installation, un lien Tailscale s'affiche : ouvre-le et connecte-toi avec ton compte Tailscale
habituel. Le serveur rejoint alors ton réseau privé, comme ton PC et ton téléphone. À la fin, le script
affiche l'adresse de Néo, du genre `https://neo-serveur.tailXXXX.ts.net`.

Ton mot de passe, tes appareils déjà connectés, ta mémoire, tes fiches, tes réglages et tes clés
(Claude, Deepgram, ElevenLabs) sont repris tels quels.

## 4. Relier ce PC

```powershell
.venv\Scripts\python.exe main.py relier https://neo-serveur.tailXXXX.ts.net
```

Ensuite, l'icône Néo du bureau ouvre le Néo en ligne et lance l'agent PC en arrière-plan.
Pour qu'il tourne toujours, même sans ouvrir la fenêtre : `.\installer-appli.ps1 -Demarrage`.

## 5. Le téléphone et la tablette

Tailscale doit être activé sur l'appareil. Dans Chrome, ouvre l'adresse de Néo, connecte-toi, puis
menu ⋮ → **Installer l'application**.

## Au quotidien

- **Mettre à jour Néo** après un changement de code : `.\envoyer-vers-serveur.ps1 -Serveur root@203.0.113.10`
  (le code seulement : ta mémoire en ligne n'est pas touchée).
- **Sauvegardes** : chaque nuit, dans `/var/backups/neo` sur le serveur (14 jours gardés).
  En récupérer une : `scp root@203.0.113.10:/var/backups/neo/neo-2026-12-24.tar.gz .`
- **Si Néo ne répond plus** : `ssh root@203.0.113.10 "systemctl restart neo"` ;
  son journal : `ssh root@203.0.113.10 "journalctl -u neo -n 80"`.

## Revenir au Néo du PC

1. Récupère la dernière sauvegarde du serveur et remplace le dossier `data` du PC par celui qu'elle contient.
2. `.venv\Scripts\python.exe main.py relier local`, puis l'icône Néo.

## Option : accès sans Tailscale (nom de domaine)

Avec un nom de domaine (ex. `neo.mondomaine.fr`, environ 10 €/an) dont l'adresse pointe vers le serveur,
Néo est joignable de partout sans Tailscale, en HTTPS (certificat automatique avec Caddy) :

```powershell
.\envoyer-vers-serveur.ps1 -Serveur root@203.0.113.10 -AvecDonnees -Trading -Domaine neo.mondomaine.fr
```

Néo est alors visible depuis tout internet, protégé par ton mot de passe (essais bloqués après 5 erreurs).
Tailscale reste plus sûr : personne d'autre que tes appareils ne voit même le serveur.
