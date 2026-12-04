# Univpop

### ▶ [Installer Univpop pour ton université : le guide pas à pas](docs/installer.md)

*English: [README.md](README.md)*

Le site des universités populaires : pour chaque université un mur, un calendrier de cours que chacun·e peut
proposer, des groupes de travail, une boîte à idées, une constitution et l'assemblée qui la change. Né à Jussieu (Paris), en service sur [univpop.fr](https://univpop.fr).

Un fichier Python, deux pages, un fichier SQLite. Aucune dépendance, aucun compte, aucun pistage.

## Installer

Sur un serveur Ubuntu vers lequel ton adresse pointe déjà :

```bash
git clone https://github.com/chenillerapide-commits/univpop-site
```

```bash
sudo bash univpop-site/deploy/install.sh ton.adresse "Nom de ton université" "Un lieu" "Un autre lieu"
```

```bash
sudo certbot --nginx --redirect -d ton.adresse
```

- **Pas à pas, en partant de zéro : [docs/installer.md](docs/installer.md)**
- Qui fait quoi, et comment les règles changent : [docs/fonctionnement.md](docs/fonctionnement.md)
- Une adresse en univpop.fr : [docs/rejoindre.md](docs/rejoindre.md)
- Mettre à jour : `sudo bash ~/univpop-site/deploy/update.sh`

## Essayer sur ton ordinateur

```bash
python3 server.py
```

Tests : `python3 -m unittest`. Tout le fonctionnement, en anglais : [docs/reference.md](docs/reference.md).

La liste de cours (`classes-jussieu.json`) et la note de mise à jour (`maj/`) fournies ici sont des exemples.

## Auteur

Écrit par **Stanislas Havryloe Semenyuk**, avec le collectif de Jussieu.

## Licence

[GNU AGPL 3.0](LICENSE) : utilise-le, change-le, fais-le tourner. Qui fait tourner une version modifiée publie
ses modifications. Toute copie et toute version modifiée garde le crédit de l'auteur : voir [NOTICE](NOTICE).
