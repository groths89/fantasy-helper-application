#!/usr/bin/env bash
# One-time setup for a fresh Ubuntu 24.04 Linode. Run as root.
set -euo pipefail

# Swap keeps a 1 GB server from running out of memory during image updates
if [ ! -f /swapfile ]; then
  fallocate -l 1G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

apt-get update
apt-get install -y docker.io docker-compose-v2 ufw unattended-upgrades
systemctl enable --now docker

ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

# GitHub Actions deploys as this user, with the SSH key you gave Linode
if ! id deploy &>/dev/null; then
  adduser --disabled-password --gecos '' deploy
fi
usermod -aG docker deploy
install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
install -m 600 -o deploy -g deploy /root/.ssh/authorized_keys /home/deploy/.ssh/authorized_keys
install -d -o deploy -g deploy /home/deploy/fantasy-helper /home/deploy/fantasy-helper/state

echo "Done. Next: create /home/deploy/fantasy-helper/.env (see .env.example)."
