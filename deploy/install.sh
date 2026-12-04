#!/usr/bin/env bash
# Installs or updates the site (the wall and the calendar) on a Debian/Ubuntu server.
#
#   sudo bash deploy/install.sh univpop.example.org
#   sudo bash deploy/install.sh saclay.univpop.fr "Saclay" "MaPS (bât. 399)" "Pelouse"
#
# After the address: the name of the university a new site starts with, then the places of its calendar.
# They are read on the first install only. Without a name, a new site starts with the example, Jussieu.
#
# A database put at /var/lib/univpop/data.sqlite beforehand (a university that moves, see --export-uni) is kept
# and gets a new owner link.
#
# Safe to run again after changing the files: it never touches an existing database.
set -euo pipefail

DOMAIN="${1:?Usage: sudo bash deploy/install.sh your.domain [\"Name\" \"Place\" ...]}"
shift
[ "$(id -u)" = 0 ] || { echo "Run this as root: sudo bash deploy/install.sh $DOMAIN"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APP=/opt/univpop
DATA=/var/lib/univpop
DB="$DATA/data.sqlite"

if systemctl is-active --quiet apache2 2>/dev/null; then
  echo "Apache is already serving this machine. This script sets up nginx and would clash with it."
  echo "Stop here and add a reverse proxy to http://127.0.0.1:8000 in Apache instead."
  exit 1
fi

echo "== Packages"
PKGS="python3 nginx certbot python3-certbot-nginx nftables curl unattended-upgrades"
if dpkg -s $PKGS >/dev/null 2>&1; then
  echo "already installed"                 # an update of the site needs nothing from the package servers
else
  export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a   # no question may wait for an answer nobody sees
  apt-get -o DPkg::Lock::Timeout=120 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 update -qq
  apt-get -o DPkg::Lock::Timeout=120 install -y -qq $PKGS
fi

echo "== Files"
id univpop >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin univpop
mkdir -p "$APP" "$DATA"
rm -rf "$APP/fonts" "$APP/maj"
cp -r "$SRC/server.py" "$SRC/index.html" "$SRC/calendrier.html" "$SRC/CONSTITUTION.md" "$SRC/icon.png" "$SRC/fonts" "$SRC/maj" "$APP/"
chmod -R a+rX "$APP"
chown -R univpop: "$DATA"
chmod 750 "$DATA"

OWNER=""
if [ ! -f "$DB" ]; then
  echo "== New site"
  SEED="$(mktemp)"
  if [ -f "$SRC/classes-jussieu.json" ]; then cp "$SRC/classes-jussieu.json" "$SEED"; else echo "[]" > "$SEED"; fi
  chmod 644 "$SEED"
  if [ "$#" -gt 0 ]; then
    # a name the site refuses must leave nothing behind: the next try is a first install again
    OUT="$(runuser -u univpop -- python3 "$APP/server.py" --db "$DB" --new-uni "$@")" || { rm -f "$DB" "$DB"-*; rm -f "$SEED"; exit 1; }
    echo "$OUT" | grep "Université ajoutée" || { echo "$OUT"; rm -f "$DB" "$DB"-* "$SEED"; exit 1; }
  else
    OUT="$(runuser -u univpop -- python3 "$APP/server.py" --db "$DB" --import jussieu "$SEED")"
  fi
  rm -f "$SEED"
  echo "$OUT" | grep "cours ajoutés" || true
  OWNER="$(echo "$OUT" | grep -o '#owner=[A-Za-z0-9_-]*' | head -n 1 || true)"
  # shown now too: if a later step stops this script, the link is not lost
  [ -z "$OWNER" ] || echo "Your owner link (keep it secret): https://$DOMAIN/$OWNER"
else
  echo "== Existing data kept: $DB"
  chown -R univpop: "$DATA"
  # a database brought from another server has no owner yet: this start gives it one
  OUT="$(runuser -u univpop -- python3 "$APP/server.py" --db "$DB" --init)"
  OWNER="$(echo "$OUT" | grep -o '#owner=[A-Za-z0-9_-]*' | head -n 1 || true)"
fi

echo "== Service"
cp "$SRC/deploy/univpop.service" /etc/systemd/system/univpop.service
systemctl daemon-reload
systemctl enable --quiet univpop
systemctl restart univpop
sleep 1
systemctl is-active --quiet univpop || { echo "The service did not start. See: journalctl -u univpop -n 30"; exit 1; }

echo "== Backups, every 6 hours"
cp "$SRC/deploy/univpop-backup.service" "$SRC/deploy/univpop-backup.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet --now univpop-backup.timer
systemctl start univpop-backup.service || true   # one copy right now, before anything else changes
journalctl -u univpop-backup.service -n 1 --no-pager -o cat || true

echo "== The old Nextcloud planning is no longer copied"   # a server installed before still has its timer: stop it
systemctl disable --quiet --now univpop-sync.timer 2>/dev/null || true
rm -f /etc/systemd/system/univpop-sync.service /etc/systemd/system/univpop-sync.timer "$APP/sync_nextcloud.py"
systemctl daemon-reload

echo "== Web server"
SITE=/etc/nginx/sites-available/univpop
HTTPS=0
if [ -f "$SITE" ] && grep -q ssl_certificate "$SITE" && grep -q "server_name $DOMAIN;" "$SITE"; then
  HTTPS=1  # certbot already added HTTPS to this file: leave it as it is,
  sed -i -E 's/client_max_body_size (32k|400k);/client_max_body_size 11m;/' "$SITE"  # but the wall takes PDFs of 10 Mo
  echo "HTTPS setup kept"
else
  sed "s/univpop\.example\.org/$DOMAIN/g" "$SRC/deploy/nginx.conf" > "$SITE"
fi
ln -sf "$SITE" /etc/nginx/sites-enabled/univpop
# Room for a crowd: as installed, nginx cuts off everyone past 768 connections at once (a browser opens up to six)
CONF=/etc/nginx/nginx.conf
sed -i -E 's/worker_connections +(512|768|1024);/worker_connections 4096;/; s/keepalive_timeout +(65|75);/keepalive_timeout 20;/' "$CONF"
grep -q '^worker_rlimit_nofile' "$CONF" || sed -i '1i worker_rlimit_nofile 16384;' "$CONF"
# One address cannot keep the site busy on its own, and a silent connection gives its place back sooner
LIMITS=/etc/nginx/conf.d/univpop-shield.conf
cp "$SRC/deploy/nginx-shield.conf" "$LIMITS"
nginx -t 2>/dev/null || sed -i '/^http2 on;/d' "$LIMITS"   # an nginx older than 1.25 does not know this line
nginx -t 2>/dev/null || { rm -f "$LIMITS"; echo "nginx refuses deploy/nginx-shield.conf: its limits are left out"; }
# What everyone reads is answered by nginx for two seconds: a flood of readers costs the site almost nothing
CACHE=/etc/nginx/conf.d/univpop-cache.conf
mkdir -p /var/cache/nginx/univpop
chown www-data: /var/cache/nginx/univpop 2>/dev/null || true
cp "$SRC/deploy/nginx-cache.conf" "$CACHE"
nginx -t 2>/dev/null || { rm -f "$CACHE"; echo "nginx refuses deploy/nginx-cache.conf: nothing is kept in front of the site"; }
nginx -t
systemctl reload nginx

echo "== Logs"   # who came is kept two days, no longer: today's file and yesterday's
ROT=/etc/logrotate.d/nginx
if [ -f "$ROT" ]; then
  sed -i -E 's/^([[:space:]]*)rotate[[:space:]]+[0-9]+/\1rotate 1/; s/^([[:space:]]*)(weekly|monthly)/\1daily/' "$ROT"
  find /var/log/nginx -maxdepth 1 -type f -name '*.log.*' ! -name '*.log.1' -delete
fi

echo "== Updates"   # the security updates install themselves, and never stop to ask about a file this script changed
[ -f /etc/apt/apt.conf.d/20auto-upgrades ] || printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
printf '%s\n' '// A file of this machine that was changed on purpose (nginx.conf) is kept as it is by every update.' \
  'Dpkg::Options { "--force-confdef"; "--force-confold"; };' > /etc/apt/apt.conf.d/52univpop

echo "== Shield"   # in the firewall: no single address may hold more than its share of the web server
install -m 755 "$SRC/deploy/shield.py" /usr/local/sbin/univpop-shield
cp "$SRC/deploy/univpop-shield.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet univpop-shield   # put back at every start of the machine
if /usr/local/sbin/univpop-shield; then
  /usr/local/sbin/univpop-shield --test || true
else
  echo "The site works without it. Run it again to see why: sudo univpop-shield"
fi

echo "== Checks"   # asked from here as a visitor would: the same public page twice, and what nginx says of the second
if [ "$HTTPS" = 1 ]; then AT="https://$DOMAIN"; PORT=443; else AT="http://$DOMAIN"; PORT=80; fi
seen() { curl -skI --max-time 5 --resolve "$DOMAIN:$PORT:127.0.0.1" "$AT/api/unis" 2>/dev/null || true; }
seen >/dev/null
SEEN="$(seen)"
if grep -qiE '^x-cache: *HIT' <<<"$SEEN"; then echo "Cache on"; else echo "Cache NOT answering (the site works without it)"; fi
if [ "$HTTPS" = 1 ]; then
  if grep -qi '^strict-transport-security:' <<<"$SEEN"; then echo "HTTPS kept by browsers"; else echo "HTTPS NOT kept by browsers: the header is missing"; fi
fi

echo
if [ "$HTTPS" = 1 ]; then
  echo "Updated: https://$DOMAIN/"
else
  echo "The site answers on http://$DOMAIN/"
  echo "Turn on HTTPS now (it asks for an email and Let's Encrypt's terms):"
  echo "    certbot --nginx --redirect -d $DOMAIN"
fi
if [ -n "$OWNER" ]; then
  echo
  echo "Your owner link, shown this one time only. Keep it secret:"
  echo "    https://$DOMAIN/$OWNER"
fi
