#!/usr/bin/env bash
# Brings a server installed from the repository up to date: fetches the new version, installs it, restarts the site.
#
#   sudo bash deploy/update.sh
#
# The data is never touched. The address is read from what the install wrote.
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "Run this as root: sudo bash deploy/update.sh"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
SITE=/etc/nginx/sites-available/univpop
[ -f "$SITE" ] || { echo "No site is installed here yet. Run deploy/install.sh first."; exit 1; }
DOMAIN="$(grep -m 1 -oE 'server_name +[^; ]+' "$SITE" | awk '{print $2}')"
[ -n "$DOMAIN" ] || { echo "The address of the site was not found in $SITE"; exit 1; }

echo "== New version"
KEEPER="$(stat -c %U "$SRC")"   # the files belong to whoever fetched them: git is run as that person, not as root
runuser -u "$KEEPER" -- git -C "$SRC" pull --ff-only
bash "$SRC/deploy/install.sh" "$DOMAIN"
