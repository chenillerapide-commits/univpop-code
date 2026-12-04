# Univpop

### ▶ [Installer Univpop pour ton université : le guide pas à pas](docs/installer.md)
### ▶ [Install Univpop for your university: the step-by-step guide](docs/install.md)

*Français : [README.fr.md](README.fr.md)*

The site of the universités populaires: for each university a wall, a calendar of classes anyone can propose,
working groups, a box of ideas, a constitution and the assembly that changes it. Born at Jussieu (Paris), in use at [univpop.fr](https://univpop.fr).

One Python file, two pages, one SQLite file. No dependency, no account, no tracking.

## Install

On an Ubuntu server whose address already points to it:

```bash
git clone https://github.com/chenillerapide-commits/univpop-site
```

```bash
sudo bash univpop-site/deploy/install.sh your.address "Name of your university" "A place" "Another place"
```

```bash
sudo certbot --nginx --redirect -d your.address
```

- **Step by step, from nothing: [docs/install.md](docs/install.md)**
- Who does what, and how the rules change: [docs/how-it-works.md](docs/how-it-works.md)
- An address in univpop.fr: [docs/join.md](docs/join.md)
- Update: `sudo bash ~/univpop-site/deploy/update.sh`

## Try it on your computer

```bash
python3 server.py
```

Tests: `python3 -m unittest`. How everything works: [docs/reference.md](docs/reference.md).

The class list (`classes-jussieu.json`) and the update note (`maj/`) that ship here are examples.

## Author

Written by **Stanislas Havryloe Semenyuk**, with the Jussieu collective.

## Licence

[GNU AGPL 3.0](LICENSE): use it, change it, run it. Whoever runs a changed version publishes their changes.
Every copy and every changed version keeps the author's credit: see [NOTICE](NOTICE).
