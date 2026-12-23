#!/usr/bin/env bash
# Installe (ou met à jour) Néo sur un serveur Linux (Ubuntu 24.04 / Debian 12), lancé en root.
# Il est appelé par envoyer-vers-serveur.ps1 depuis le PC, avec l'archive envoyée :
#     bash installer-serveur.sh /tmp/neo-envoi.tar.gz
# Variables possibles (mises par envoyer-vers-serveur.ps1) :
#     DOMAINE=neo.mondomaine.fr  → HTTPS public avec Caddy (sinon : Tailscale, accès privé, recommandé)
#     TRADING=1                  → installe Docker et lance Freqtrade (Néo Trading)
set -euo pipefail

ARCHIVE="${1:?Donne le chemin de l archive envoyée par le PC}"
DOSSIER=/opt/neo
PYTHON_VERSION=3.15
PORT=5000
DOMAINE="${DOMAINE:-}"
TRADING="${TRADING:-0}"

etape() { echo; echo "=== $* ==="; }
[ "$(id -u)" = 0 ] || { echo "À lancer en root (ou avec sudo)."; exit 1; }

etape "Paquets du système"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q curl ca-certificates tar build-essential libffi-dev ufw cron

etape "Mémoire de secours (swap) si le serveur a peu de mémoire"
if [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 3500000 ] && [ "$(awk 'NR>1' /proc/swaps | wc -l)" = 0 ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -q vm.swappiness=20 && echo 'vm.swappiness=20' > /etc/sysctl.d/90-neo.conf
  echo "Swap de 2 Go créé."
else
  echo "Pas besoin (ou déjà présent)."
fi

etape "Utilisateur « neo » et dossier $DOSSIER"
id neo >/dev/null 2>&1 || useradd --system --create-home --home-dir "$DOSSIER" --shell /usr/sbin/nologin neo
mkdir -p "$DOSSIER"
systemctl stop neo 2>/dev/null || true
# Le code est remplacé ; data/ et .env ne sont remplacés que s'ils sont dans l'archive (premier envoi)
tar -xzf "$ARCHIVE" -C "$DOSSIER"
chown -R neo:neo "$DOSSIER"
[ -f "$DOSSIER/.env" ] && chmod 600 "$DOSSIER/.env"
rm -f "$ARCHIVE"

etape "Python $PYTHON_VERSION (le même que sur le PC) et les modules de Néo"
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi
sudo -u neo -H bash -c "cd $DOSSIER && uv python install $PYTHON_VERSION && \
  { [ -x .venv/bin/python ] || uv venv --python $PYTHON_VERSION .venv; } && \
  uv pip install --python .venv/bin/python -r requirements.txt"

etape "Service Néo (démarre tout seul, redémarre s'il plante)"
cat > /etc/systemd/system/neo.service <<EOF
[Unit]
Description=Néo, assistant personnel
After=network-online.target
Wants=network-online.target

[Service]
User=neo
WorkingDirectory=$DOSSIER
Environment=NEO_MODE=serveur
Environment=NEO_HOTE=127.0.0.1
Environment=NEO_PORT=$PORT
Environment=NEO_ADRESSE_PUBLIQUE=$DOMAINE
Environment=PYTHONUNBUFFERED=1
ExecStart=$DOSSIER/.venv/bin/python main.py interface
Restart=always
RestartSec=5
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now neo
systemctl restart neo

etape "Pare-feu : seulement SSH$( [ -n "$DOMAINE" ] && echo ' et HTTPS' )"
ufw allow OpenSSH >/dev/null
if [ -n "$DOMAINE" ]; then ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; fi
ufw --force enable >/dev/null

if [ -n "$DOMAINE" ]; then
  etape "HTTPS public avec Caddy pour $DOMAINE"
  if ! command -v caddy >/dev/null; then
    apt-get install -y -q debian-keyring debian-archive-keyring apt-transport-https gnupg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -q && apt-get install -y -q caddy
  fi
  cat > /etc/caddy/Caddyfile <<EOF
$DOMAINE {
	encode gzip
	reverse_proxy 127.0.0.1:$PORT {
		flush_interval -1
	}
}
EOF
  systemctl reload caddy || systemctl restart caddy
  ADRESSE="https://$DOMAINE"
else
  etape "Accès privé avec Tailscale (comme ton PC et ton téléphone)"
  command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
  if ! tailscale status >/dev/null 2>&1; then
    echo "Ouvre le lien qui va s'afficher pour ajouter ce serveur à ton réseau Tailscale :"
    tailscale up --hostname=neo-serveur
  fi
  tailscale serve --bg "$PORT" >/dev/null
  ADRESSE="https://$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
fi

if [ "$TRADING" = 1 ]; then
  etape "Néo Trading : Docker et Freqtrade"
  command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh
  usermod -aG docker neo
  (cd "$DOSSIER/trading-moteurs" && docker compose --env-file ../.env up -d)
  systemctl restart neo
fi

etape "Sauvegarde automatique chaque nuit (14 jours gardés, dans /var/backups/neo)"
cat > /etc/cron.daily/neo-sauvegarde <<EOF
#!/bin/sh
mkdir -p /var/backups/neo
tar -czf /var/backups/neo/neo-\$(date +%Y-%m-%d).tar.gz -C $DOSSIER data .env 2>/dev/null
find /var/backups/neo -name 'neo-*.tar.gz' -mtime +14 -delete
EOF
chmod 755 /etc/cron.daily/neo-sauvegarde

etape "Sécurité : SSH par clé seulement, blocage des attaques répétées, mises à jour de sécurité automatiques"
apt-get install -y -q fail2ban unattended-upgrades >/dev/null
systemctl enable --now fail2ban >/dev/null 2>&1 || true
systemctl enable --now unattended-upgrades >/dev/null 2>&1 || true
if [ -s /root/.ssh/authorized_keys ]; then
  # « 01- » : sshd garde la PREMIÈRE valeur lue, ce fichier passe donc avant les autres
  printf 'PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
' > /etc/ssh/sshd_config.d/01-neo.conf
  if sshd -t; then
    systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true
    echo "SSH : connexion par clé uniquement."
  else
    rm -f /etc/ssh/sshd_config.d/01-neo.conf
    echo "⚠ Réglage SSH refusé par sshd -t : laissé tel quel."
  fi
else
  echo "⚠ Aucune clé SSH pour root : la connexion par mot de passe reste permise (sinon tu serais bloqué)."
fi

etape "Chien de garde : redémarre Néo si le desk de trading est figé depuis plus de 5 minutes"
cat > /usr/local/bin/neo-surveillance <<'EOS'
#!/bin/sh
# Le desk écrit data/battement toutes les 15 s. S'il ne l'a pas fait depuis 5 min alors que le service tourne
# depuis plus de 5 min, la boucle est bloquée : on redémarre (les positions sont rechargées depuis desk.json).
F=/opt/neo/data/battement
systemctl is-active --quiet neo || exit 0
[ -f "$F" ] || exit 0
maintenant=$(date +%s)
age=$(( maintenant - $(stat -c %Y "$F") ))
debut=$(date -d "$(systemctl show neo -p ActiveEnterTimestamp --value)" +%s 2>/dev/null || echo "$maintenant")
if [ "$age" -gt 300 ] && [ $(( maintenant - debut )) -gt 300 ]; then
  logger -t neo-surveillance "desk figé depuis ${age} s : redémarrage de Néo"
  systemctl restart neo
fi
EOS
chmod 755 /usr/local/bin/neo-surveillance
echo '*/2 * * * * root /usr/local/bin/neo-surveillance' > /etc/cron.d/neo-surveillance
chmod 644 /etc/cron.d/neo-surveillance

etape "Mot de passe"
if sudo -u neo -H bash -c "cd $DOSSIER && .venv/bin/python -c 'from neo import acces; exit(0 if acces.mot_de_passe_defini() else 1)'"; then
  echo "Le mot de passe de ton PC a été repris (data/acces.json)."
elif [ -t 0 ]; then
  sudo -u neo -H bash -c "cd $DOSSIER && .venv/bin/python main.py acces"
  systemctl restart neo
else
  echo "Choisis-le : sudo -u neo -H bash -c 'cd $DOSSIER && .venv/bin/python main.py acces'"
fi

sleep 3
if systemctl is-active --quiet neo; then
  echo; echo "✅ Néo est en ligne : $ADRESSE"
else
  echo; echo "⚠ Néo ne tourne pas. Journal : journalctl -u neo -n 50"
  exit 1
fi
