#!/usr/bin/env bash
# Install distro-packaged Docker Engine + Compose plugin on Ubuntu 24.04 LTS.
# Run from the cloud provider console as root or with sudo. Does not create accounts,
# change SSH policy, open the app port, or deploy the application.
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash scripts/provision_ubuntu_cloud_host.sh" >&2
  exit 2
fi
if [[ ! -r /etc/os-release ]]; then
  echo "Cannot identify Linux distribution; no changes made." >&2
  exit 2
fi
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
  echo "Supported target: Ubuntu 24.04 LTS only. Detected: ${PRETTY_NAME:-unknown}; no changes made." >&2
  exit 2
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends docker.io docker-compose-v2 ufw ca-certificates
systemctl enable --now docker

# Preserve SSH access and expose only the reverse proxy. Never expose 8765.
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw deny 8765/tcp
ufw --force enable

docker --version
docker compose version
ufw status verbose
cat <<'NOTICE'
Host preparation complete. Review SSH access and firewall rules from a second session
before closing the current session. Upload/extract the project as the deployment user,
create .env locally with scripts/bootstrap_cloud_env.py, then run scripts/cloud_preflight.py.
Do not add untrusted users to the docker group (it is effectively root-equivalent).
NOTICE
