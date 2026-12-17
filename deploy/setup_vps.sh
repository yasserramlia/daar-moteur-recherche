#!/usr/bin/env bash
# prépare une VM Ubuntu neuve, lancé par aws_daar.sh (ou à la main avec sudo)
set -euo pipefail

if [[ $EUID -ne 0 ]]; then echo "Lancez ce script avec sudo." >&2; exit 1; fi
export DEBIAN_FRONTEND=noninteractive

echo "==> Paquets de base"
apt-get update -q
apt-get install -y -q ca-certificates curl git

echo "==> Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker
SUDO_USER_NAME="${SUDO_USER:-ubuntu}"
usermod -aG docker "$SUDO_USER_NAME" || true

echo "==> Pare-feu : ports 80 et 443"
# les images Ubuntu d'Oracle rejettent tout dans iptables, sur AWS c'est le groupe de sécurité qui filtre
if iptables -S INPUT 2>/dev/null | grep -q -- '-j REJECT'; then
  apt-get install -y -q iptables-persistent netfilter-persistent
  for port in 80 443; do
    if ! iptables -C INPUT -p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT 2>/dev/null; then
      iptables -I INPUT 1 -p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT
    fi
  done
  netfilter-persistent save
else
  echo "   pas de règle REJECT locale : rien à faire (pare-feu géré par le fournisseur)"
fi

echo "==> gitlab-runner"
if ! command -v gitlab-runner >/dev/null; then
  curl -fsSL https://packages.gitlab.com/install/repositories/runner/gitlab-runner/script.deb.sh | bash
  apt-get install -y -q gitlab-runner
fi
usermod -aG docker gitlab-runner
# ce fichier fait échouer les jobs du runner shell à l'étape "prepare environment"
rm -f /home/gitlab-runner/.bash_logout
systemctl restart gitlab-runner || true

echo "==> Données persistantes"
mkdir -p /srv/daar/data
chown -R gitlab-runner:gitlab-runner /srv/daar

echo "==> Swap (4 Go)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q /swapfile /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

cat <<EOF

Installation terminée.
  docker      : $(docker --version)
  compose     : $(docker compose version)
  runner      : $(gitlab-runner --version | head -1)
  IP publique : $(curl -fsS https://ifconfig.me || echo "?")

Étape suivante : enregistrer le runner (deploy/DEPLOY.md, étape 4) :
  sudo gitlab-runner register --non-interactive --url https://gitlab.com \\
       --token glrt-XXXXXXXX --executor shell
EOF
