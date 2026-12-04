# Install Univpop

*Français : [installer.md](installer.md)*

You need a small server (VPS) running Ubuntu 24.04 and an address that points to it:
your own domain name, or an address in univpop.fr ([join.md](join.md)).

## 1. Connect to the server

In a terminal (Mac: "Terminal", Windows: "PowerShell"), with the user and IP address your host gave you:

```bash
ssh ubuntu@203.0.113.7
```

The password does not show while you type it.

## 2. Install

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone https://github.com/chenillerapide-commits/univpop-site
```

Your address, the name of your university, then the places of your classes:

```bash
sudo bash univpop-site/deploy/install.sh saclay.univpop.fr "Saclay" "MaPS (bât. 399)" "Pelouse"
```

The end prints the **owner link**, once only. Keep it secret.

## 3. Turn on HTTPS

```bash
sudo certbot --nginx --redirect -d saclay.univpop.fr
```

If it fails, the address does not point to the server yet: wait, then try again.

## 4. Name the first members

Open the owner link. Type the names your general assembly chose: admins (calendar), coms (wall),
six constituants. Each name gets a personal link to hand over.
What comes next: [how-it-works.md](how-it-works.md).

## Update

```bash
sudo bash ~/univpop-site/deploy/update.sh
```

## Back up

The server keeps a copy every six hours. To bring it home, from your computer:

```bash
ssh ubuntu@203.0.113.7 'sudo tar -C /var/lib/univpop -cz backups' > univpop-backup.tar.gz
```

## If something goes wrong

- **The site does not start**: `sudo journalctl -u univpop -n 30`
- **Owner link lost** (replace `http://127.0.0.1:8000` with your address in what is printed):

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --reset-owner --init
```
