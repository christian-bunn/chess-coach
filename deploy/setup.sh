#!/usr/bin/env bash
# Put a copy of Chess Coach on this server, behind https and a passcode. Run it on the server, from the folder the
# code was cloned into:
#
#     ./deploy/setup.sh 203.0.113.7            the server's public IP address, or
#     ./deploy/setup.sh chess.example.com      a name of your own that already points at it
#
# It's safe to run again (after `git pull`, say): the passcode and the progress are kept.
# What it does: installs Docker if it isn't there, lets web traffic through this machine's own firewall, makes a
# passcode the first time, builds the coach and starts it. On a small server (under 2 GB of memory) it also adds
# swap and gives the engine less memory. See deploy/README.md for the steps before and after.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n%s\n' "$1"; }
[ "$(uname -s)" = "Linux" ] || { say "This is for the server (Linux), not your own computer. There, use ./start.sh."; exit 1; }
[ $# -eq 1 ] || { say "Say where it is: ./deploy/setup.sh <the server's public IP address, or its name>"; exit 1; }

where="$1"
if [[ "$where" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  # A certificate needs a name. sslip.io gives every address one for nothing: 203-0-113-7.sslip.io is 203.0.113.7.
  domain="${where//./-}.sslip.io"
else
  domain="$where"
fi

# Oracle's other free server has 1 GB of memory: enough to run the coach, with the engine's tables kept small
# (below), but not to build it. Swap (disk used as slow memory) covers the build and the odd busy moment.
memory_mb="$(awk '/^MemTotal:/ { print int($2 / 1024) }' /proc/meminfo)"
small=""
[ "$memory_mb" -ge 2000 ] || small="yes"
if [ -n "$small" ] && [ -z "$(sudo swapon --show --noheadings)" ]; then
  say "A small server ($memory_mb MB of memory): giving it 2 GB of swap..."
  if [ ! -f /swapfile ]; then
    sudo fallocate -l 2G /swapfile || sudo dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile >/dev/null
  fi
  sudo swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

if ! command -v docker >/dev/null || ! sudo docker compose version >/dev/null 2>&1; then
  say "Installing Docker..."
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose-v2 docker-buildx
fi

# Oracle's Ubuntu images let only SSH in. (Its docs say to change iptables for this, and not to use ufw.) The other
# half is Oracle's own firewall, in its website: see deploy/README.md.
if command -v iptables >/dev/null; then
  for port in 80 443; do
    if ! sudo iptables -C INPUT -m state --state NEW -p tcp --dport "$port" -j ACCEPT 2>/dev/null; then
      sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport "$port" -j ACCEPT 2>/dev/null ||
        sudo iptables -I INPUT -m state --state NEW -p tcp --dport "$port" -j ACCEPT
    fi
  done
  if command -v netfilter-persistent >/dev/null; then sudo netfilter-persistent save >/dev/null; fi
fi

new=""
if [ ! -f .env ] || ! grep -q '^COACH_PASSCODE=' .env; then
  # Four groups of five, from letters and digits that can't be mistaken for each other: easy to type on a phone,
  # and far too many to guess (about 100 bits).
  passcode="$(python3 -c "import secrets; a = 'abcdefghjkmnpqrstuvwxyz23456789'; print('-'.join(''.join(secrets.choice(a) for _ in range(5)) for _ in range(4)))")"
  umask 077
  printf 'COACH_PASSCODE=%s\n' "$passcode" >.env
  new="yes"
fi
# Less memory for the engine on a small server, unless you've said how much yourself.
if [ -n "$small" ] && ! grep -q '^COACH_ENGINE_HASH_MB=' .env; then
  printf 'COACH_ENGINE_HASH_MB=32\n' >>.env
fi
# The name can change (a new address, a name of your own); the passcode stays.
grep -v '^COACH_DOMAIN=' .env >.env.next || true
printf 'COACH_DOMAIN=%s\n' "$domain" >>.env.next
mv .env.next .env
chmod 600 .env

say "Building the coach and starting it. The first time takes a few minutes..."
sudo docker compose up -d --build

for _ in $(seq 1 60); do
  if sudo docker compose exec -T coach python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" 2>/dev/null; then
    ready="yes"
    break
  fi
  sleep 2
done
[ -n "${ready:-}" ] || { say "The coach didn't start. See why with: sudo docker compose -f deploy/docker-compose.yml logs coach"; exit 1; }

say "Chess Coach is running at  https://$domain"
if [ -n "$new" ] && [ ! -t 1 ]; then
  # Not a terminal (a script ran this, or it's going to a log): the passcode isn't written where it would be kept.
  say "It has a new passcode, which isn't shown here because this isn't a terminal. Read it on the server with:  sed -n 's/^COACH_PASSCODE=//p' $PWD/.env"
  say "Give that to the people it's for. Each of them picks a name of their own when they first open it."
elif [ -n "$new" ]; then
  say "Its passcode is:  $(sed -n 's/^COACH_PASSCODE=//p' .env)"
  say "Give that to the people it's for. Each of them picks a name of their own when they first open it. The passcode is kept in deploy/.env on this server, and nowhere else."
else
  say "The passcode is the one from before (it's in deploy/.env on this server)."
fi
say "If the page doesn't open, the usual reason is Oracle's own firewall: ports 80 and 443 have to be let in there too (deploy/README.md, step 2)."
