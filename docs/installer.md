# Installer Univpop

*English: [install.md](install.md)*

Il te faut un petit serveur (VPS) sous Ubuntu 24.04 et une adresse qui pointe vers lui :
ton propre nom de domaine, ou une adresse en univpop.fr ([rejoindre.md](rejoindre.md)).

## 1. Se connecter au serveur

Dans un terminal (Mac : « Terminal », Windows : « PowerShell »), avec l'utilisateur et l'adresse IP donnés par l'hébergeur :

```bash
ssh ubuntu@203.0.113.7
```

Le mot de passe ne s'affiche pas quand tu le tapes.

## 2. Installer

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone https://github.com/chenillerapide-commits/univpop-site
```

Ton adresse, le nom de ton université, puis les lieux de vos cours :

```bash
sudo bash univpop-site/deploy/install.sh saclay.univpop.fr "Saclay" "MaPS (bât. 399)" "Pelouse"
```

La fin affiche le **lien propriétaire**, une seule fois. Garde-le secret.

## 3. Activer HTTPS

```bash
sudo certbot --nginx --redirect -d saclay.univpop.fr
```

Si ça échoue, l'adresse ne pointe pas encore vers le serveur : attends, puis recommence.

## 4. Nommer les premiers membres

Ouvre le lien propriétaire. Tape les noms choisis par votre assemblée générale : admins (calendrier),
coms (mur), six constituant·es. Chaque nom reçoit un lien personnel à lui remettre.
La suite : [fonctionnement.md](fonctionnement.md).

## Mettre à jour

```bash
sudo bash ~/univpop-site/deploy/update.sh
```

## Sauvegarder

Le serveur garde une copie toutes les six heures. Pour la rapatrier, depuis ton ordinateur :

```bash
ssh ubuntu@203.0.113.7 'sudo tar -C /var/lib/univpop -cz backups' > univpop-sauvegarde.tar.gz
```

## En cas de problème

- **Le site ne démarre pas** : `sudo journalctl -u univpop -n 30`
- **Lien propriétaire perdu** (remplace `http://127.0.0.1:8000` par ton adresse dans ce qui s'affiche) :

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --reset-owner --init
```
