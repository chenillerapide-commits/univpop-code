# Guide : installer Univpop

*English: [guide.en.md](guide.en.md)*

<details>
<summary><b>Je sais comment m'y prendre</b></summary>

| | |
|---|---|
| Système | Ubuntu 24.04, 1 cœur, 1 Go |
| DNS | `A` → IP du serveur |
| Code | `git clone https://github.com/chenillerapide-commits/univpop-code` |
| Installer | `sudo bash univpop-code/deploy/install.sh ADRESSE "Nom" "Lieu" "Lieu"` |
| HTTPS | `sudo certbot --nginx --redirect -d ADRESSE` |
| Lien propriétaire | fin de l'installation, une seule fois |
| Mettre à jour | `sudo bash ~/univpop-code/deploy/update.sh` |
| Nouveau lien propriétaire | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --reset-owner --init` |
| Renommer | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --rename-uni saclay "Nouveau nom"` |
| Lister une autre université | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --link "Nom" https://…` |
| La retirer | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --unlink "Nom"` |
| Programme | `/opt/univpop` |
| Données | `/var/lib/univpop/data.sqlite`, `/var/lib/univpop/data.files/` |
| Sauvegardes | `/var/lib/univpop/backups/`, toutes les 6 h |
| Service | `univpop` (systemd), `127.0.0.1:8000`, derrière nginx |
| Journal | `sudo journalctl -u univpop` |
| Ports | 80, 443 |
</details>

Une heure, quelques euros par mois. Aucune connaissance demandée : copie chaque commande, appuie sur Entrée,
attends qu'elle finisse.

Les lignes ▸ sont des cas particuliers : clique dessus seulement si ça te concerne.
Les lignes 🤖 contiennent un texte à coller dans une IA, qui te guide quand le guide ne suffit plus.

## Avant de commencer

Il te faut trois choses :

1. **Un serveur** : un « VPS » sous **Ubuntu 24.04**, le plus petit proposé, chez n'importe quel hébergeur.
   Il te donne une **adresse IP** (comme `203.0.113.7`), un **utilisateur** (souvent `ubuntu`) et un **mot de passe**.
2. **Une adresse** pour le site, qui pointe vers ce serveur.
3. **Les noms des lieux** de vos cours (« Amphi 111 », « Cour »…). Ils se changent ensuite.

<details>
<summary>🤖 Je ne sais pas quel serveur louer, ni comment</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
Je veux louer un serveur pour y installer Univpop, le site d'une université populaire. Je n'ai jamais loué de serveur.

Le décor :
- Univpop est un logiciel libre : https://github.com/chenillerapide-commits/univpop-code
- Le guide que je suis : https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.md
- Il s'installe sur un serveur Ubuntu 24.04 avec : sudo bash univpop-code/deploy/install.sh MON.ADRESSE "Nom" "Lieu"
- Sur le serveur : le code est dans /opt/univpop, les données dans /var/lib/univpop/data.sqlite, le service s'appelle « univpop » (systemd), nginx est devant, HTTPS vient de certbot.

Le but : j'ai loué le plus petit VPS sous Ubuntu 24.04 (1 cœur, 1 ou 2 Go de mémoire, quelques euros par mois), et j'ai noté son adresse IP, son nom d'utilisateur et son mot de passe ou sa clé. Quand c'est fait, dis-moi de reprendre le guide à l'étape 1.

Comment m'aider :
- Je débute : une seule étape à la fois, avec exactement quoi cliquer ou quoi taper.
- Après chaque étape, attends que je te dise ce que je vois. Demande-moi de coller ce que l'écran affiche.
- Ne me demande jamais un mot de passe, ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ». Si j'en colle un par erreur, dis-moi de le remplacer.
- Reste sur la méthode du guide : ne me propose pas un autre logiciel ni une autre façon d'installer.
- Avant toute commande qui efface ou remplace quelque chose, préviens-moi et dis-moi comment en garder une copie.

Commence par me demander dans quel pays je suis, mon budget, et si j'ai déjà un hébergeur en tête.
```
</details>

<details>
<summary>Je veux une adresse en univpop.fr</summary>

Suis [rejoindre.md](rejoindre.md), puis reviens ici.
</details>

<details>
<summary>J'ai mon propre nom de domaine</summary>

Chez celui qui te l'a vendu, ouvre la « zone DNS » et ajoute une entrée :

- type : `A`
- nom : vide, ou un sous-domaine
- cible : l'adresse IP du serveur

Ça prend de quelques minutes à une heure.
</details>

<details>
<summary>🤖 Je ne trouve pas où faire ça chez mon vendeur de nom de domaine</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
J'ai un nom de domaine et un serveur. Je dois faire pointer le nom vers le serveur avec une entrée DNS de type A, et je ne trouve pas comment.

Le décor :
- Univpop est un logiciel libre : https://github.com/chenillerapide-commits/univpop-code
- Le guide que je suis : https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.md
- Il s'installe sur un serveur Ubuntu 24.04 avec : sudo bash univpop-code/deploy/install.sh MON.ADRESSE "Nom" "Lieu"
- Sur le serveur : le code est dans /opt/univpop, les données dans /var/lib/univpop/data.sqlite, le service s'appelle « univpop » (systemd), nginx est devant, HTTPS vient de certbot.

Le but : la commande « ping -c 1 MON.ADRESSE » affiche l'adresse IP de mon serveur. Quand c'est fait, dis-moi de reprendre le guide à l'étape 1.

Comment m'aider :
- Je débute : une seule étape à la fois, avec exactement quoi cliquer ou quoi taper.
- Après chaque étape, attends que je te dise ce que je vois. Demande-moi de coller ce que l'écran affiche.
- Ne me demande jamais un mot de passe, ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ». Si j'en colle un par erreur, dis-moi de le remplacer.
- Reste sur la méthode du guide : ne me propose pas un autre logiciel ni une autre façon d'installer.
- Avant toute commande qui efface ou remplace quelque chose, préviens-moi et dis-moi comment en garder une copie.

Commence par me demander chez qui j'ai acheté le nom de domaine, et quelle adresse exacte je veux pour le site.
```
</details>

Dans les commandes ci-dessous, remplace `ubuntu`, `203.0.113.7`, `saclay.univpop.fr`, `Saclay` et les lieux par les tiens.

## 1. Se connecter au serveur

Ouvre un terminal : **Terminal** sur Mac et Linux, **PowerShell** sur Windows.

```bash
ssh ubuntu@203.0.113.7
```

- À la question `Are you sure you want to continue connecting`, réponds `yes`.
- Tape le mot de passe. **Rien ne s'affiche pendant que tu tapes**, c'est normal.

**Tu dois voir** une ligne qui finit par `$` ou `#` : tu es dans le serveur.

<details>
<summary>« Permission denied »</summary>

Mauvais utilisateur ou mauvais mot de passe. Relis le message de l'hébergeur : l'utilisateur peut être `root` ou `debian`.
</details>

<details>
<summary>L'hébergeur m'a donné une clé, pas un mot de passe</summary>

Indique le fichier de la clé :

```bash
ssh -i chemin/vers/la-cle ubuntu@203.0.113.7
```
</details>

<details>
<summary>Il me demande de changer le mot de passe</summary>

Tape l'ancien, puis le nouveau deux fois. Il te déconnecte : reconnecte-toi avec le nouveau.
</details>

<details>
<summary>🤖 Je n'arrive toujours pas à me connecter</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
Je dois me connecter à mon serveur avec la commande ssh, et ça ne marche pas.

Le décor :
- Univpop est un logiciel libre : https://github.com/chenillerapide-commits/univpop-code
- Le guide que je suis : https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.md
- Il s'installe sur un serveur Ubuntu 24.04 avec : sudo bash univpop-code/deploy/install.sh MON.ADRESSE "Nom" "Lieu"
- Sur le serveur : le code est dans /opt/univpop, les données dans /var/lib/univpop/data.sqlite, le service s'appelle « univpop » (systemd), nginx est devant, HTTPS vient de certbot.

Le but : je vois l'invite du serveur (une ligne qui finit par $ ou #). Quand c'est fait, dis-moi de reprendre le guide à l'étape 2.

Comment m'aider :
- Je débute : une seule étape à la fois, avec exactement quoi cliquer ou quoi taper.
- Après chaque étape, attends que je te dise ce que je vois. Demande-moi de coller ce que l'écran affiche.
- Ne me demande jamais un mot de passe, ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ». Si j'en colle un par erreur, dis-moi de le remplacer.
- Reste sur la méthode du guide : ne me propose pas un autre logiciel ni une autre façon d'installer.
- Avant toute commande qui efface ou remplace quelque chose, préviens-moi et dis-moi comment en garder une copie.

Commence par me demander mon ordinateur (Mac, Windows, Linux), mon hébergeur, la commande exacte que j'ai tapée (sans mot de passe) et le message exact affiché.
```
</details>

## 2. Installer

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone https://github.com/chenillerapide-commits/univpop-code
```

Ton adresse, le nom de ton université, puis tes lieux, chacun entre guillemets :

```bash
sudo bash univpop-code/deploy/install.sh saclay.univpop.fr "Saclay" "MaPS (bât. 399)" "Pelouse"
```

**Tu dois voir**, à la fin :

```
The site answers on http://saclay.univpop.fr/
Your owner link, shown this one time only. Keep it secret:
    https://saclay.univpop.fr/#owner=…
```

**Copie ce lien propriétaire tout de suite, dans un endroit sûr.** C'est le mot de passe du site : ne l'envoie à personne.

<details>
<summary>« sudo » demande un mot de passe</summary>

C'est le même que pour te connecter. Il ne s'affiche pas non plus.
</details>

<details>
<summary>Mon utilisateur est « root »</summary>

Les commandes sont les mêmes. Si le serveur répond `sudo: command not found`, lance d'abord :

```bash
apt update && apt install -y sudo
```
</details>

<details>
<summary>« destination path 'univpop-code' already exists »</summary>

Le code est déjà là. Passe à la commande suivante.
</details>

<details>
<summary>« Nom invalide »</summary>

Le nom de l'université est refusé. Choisis-en un autre et relance la même commande.
</details>

<details>
<summary>« Apache is already serving this machine »</summary>

Ce serveur héberge déjà autre chose. Loue un serveur neuf pour Univpop.
</details>

<details>
<summary>« The service did not start »</summary>

Cette commande montre pourquoi :

```bash
sudo journalctl -u univpop -n 30
```
</details>

<details>
<summary>🤖 L'installation s'arrête sur une autre erreur</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
Je suis connecté·e à mon serveur et la commande d'installation d'Univpop s'arrête sur une erreur.

Le décor :
- Univpop est un logiciel libre : https://github.com/chenillerapide-commits/univpop-code
- Le guide que je suis : https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.md
- Il s'installe sur un serveur Ubuntu 24.04 avec : sudo bash univpop-code/deploy/install.sh MON.ADRESSE "Nom" "Lieu"
- Sur le serveur : le code est dans /opt/univpop, les données dans /var/lib/univpop/data.sqlite, le service s'appelle « univpop » (systemd), nginx est devant, HTTPS vient de certbot.

Le but : la commande d'installation se termine par « The site answers on http://… » et affiche le lien propriétaire. Elle peut être relancée autant de fois qu'il faut : elle ne touche jamais à des données existantes. Quand c'est fait, dis-moi de reprendre le guide à l'étape 3.

Comment m'aider :
- Je débute : une seule étape à la fois, avec exactement quoi cliquer ou quoi taper.
- Après chaque étape, attends que je te dise ce que je vois. Demande-moi de coller ce que l'écran affiche.
- Ne me demande jamais un mot de passe, ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ». Si j'en colle un par erreur, dis-moi de le remplacer.
- Reste sur la méthode du guide : ne me propose pas un autre logiciel ni une autre façon d'installer.
- Avant toute commande qui efface ou remplace quelque chose, préviens-moi et dis-moi comment en garder une copie.

Commence par me demander de coller les 30 dernières lignes affichées, en me rappelant d'en retirer tout lien qui contient « #owner= ».
```
</details>

## 3. Activer HTTPS

```bash
sudo certbot --nginx --redirect -d saclay.univpop.fr
```

Il demande une adresse mail, puis d'accepter les conditions (`Y`), puis de recevoir des nouvelles (`N`).

**Tu dois voir** `Congratulations!`. Ouvre `https://saclay.univpop.fr` dans ton navigateur : le site est là.

<details>
<summary>La commande échoue</summary>

L'adresse ne pointe pas encore vers le serveur. Vérifie :

```bash
ping -c 1 saclay.univpop.fr
```

- Si l'adresse IP affichée n'est pas celle de ton serveur : attends, puis recommence.
- Si c'est la bonne : chez l'hébergeur, vérifie que les ports 80 et 443 sont ouverts.
</details>

<details>
<summary>🤖 Ça échoue encore</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
Univpop est installé sur mon serveur et répond en http, mais la commande « sudo certbot --nginx --redirect -d MON.ADRESSE » échoue.

Le décor :
- Univpop est un logiciel libre : https://github.com/chenillerapide-commits/univpop-code
- Le guide que je suis : https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.md
- Il s'installe sur un serveur Ubuntu 24.04 avec : sudo bash univpop-code/deploy/install.sh MON.ADRESSE "Nom" "Lieu"
- Sur le serveur : le code est dans /opt/univpop, les données dans /var/lib/univpop/data.sqlite, le service s'appelle « univpop » (systemd), nginx est devant, HTTPS vient de certbot.

Le but : https://MON.ADRESSE ouvre le site dans mon navigateur, sans avertissement. Quand c'est fait, dis-moi de reprendre le guide à l'étape 4.

Comment m'aider :
- Je débute : une seule étape à la fois, avec exactement quoi cliquer ou quoi taper.
- Après chaque étape, attends que je te dise ce que je vois. Demande-moi de coller ce que l'écran affiche.
- Ne me demande jamais un mot de passe, ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ». Si j'en colle un par erreur, dis-moi de le remplacer.
- Reste sur la méthode du guide : ne me propose pas un autre logiciel ni une autre façon d'installer.
- Avant toute commande qui efface ou remplace quelque chose, préviens-moi et dis-moi comment en garder une copie.

Commence par me demander mon adresse, ce qu'affiche « ping -c 1 MON.ADRESSE », et le message exact de certbot.
```
</details>

## 4. Nommer les premiers membres

Ouvre le lien propriétaire dans ton navigateur.

![L'écran du propriétaire](img/proprietaire.jpg)

Tape un nom, appuie sur « Inscrire » : un **lien personnel** s'affiche, une seule fois. Remets-le à cette personne.

- **Admins** : tiennent le calendrier.
- **Coms** : tiennent le mur.
- **Constituant·es** : six, forment l'assemblée.

Ensuite les membres se choisissent entre eux : [fonctionnement.md](fonctionnement.md).

<details>
<summary>J'ai perdu le lien propriétaire</summary>

Sur le serveur :

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --reset-owner --init
```

Un nouveau lien s'affiche. Remplace `http://127.0.0.1:8000` par `https://` et ton adresse. L'ancien ne marche plus.
</details>

## C'est fini

Le site tourne tout seul, redémarre tout seul et se sauvegarde tout seul.

## Mettre à jour

Connecte-toi (étape 1), puis :

```bash
sudo bash ~/univpop-code/deploy/update.sh
```

**Tu dois voir** `Updated: https://saclay.univpop.fr/`. Les données ne sont pas touchées.

## Sauvegarder

Le serveur garde une copie toutes les six heures. De temps en temps, rapatrie-les chez toi.

Sur le serveur :

```bash
sudo tar -C /var/lib/univpop -czf ~/sauvegarde.tar.gz backups
```

Sur ton ordinateur, dans un nouveau terminal :

```bash
scp ubuntu@203.0.113.7:sauvegarde.tar.gz .
```

Garde ce fichier pour toi : il contient ce que les gens ont laissé aux admins.

<details>
<summary>Revenir à une sauvegarde</summary>

Sur le serveur. Regarde les copies, choisis la dernière bonne :

```bash
ls /var/lib/univpop/backups/
```

```bash
sudo systemctl stop univpop
```

Avec le nom de la copie choisie :

```bash
sudo -u univpop cp /var/lib/univpop/backups/calendrier-AAAAMMJJ-HHMMSS.sqlite /var/lib/univpop/data.sqlite
```

```bash
sudo -u univpop cp -r /var/lib/univpop/backups/pdf/. /var/lib/univpop/data.files/
```

```bash
sudo systemctl start univpop
```

Tout redevient comme au moment de cette copie, liens des membres et lien propriétaire compris.
</details>

## En cas de panne

Connecte-toi (étape 1). Le plus souvent, ceci suffit :

```bash
sudo systemctl restart univpop nginx
```

Sinon, regarde ce que dit le site :

```bash
sudo journalctl -u univpop -n 30 --no-pager
```

<details>
<summary>« Votre connexion n'est pas privée » dans le navigateur</summary>

Le certificat HTTPS n'a pas été renouvelé. Relance :

```bash
sudo certbot renew
```
</details>

<details>
<summary>Le serveur a redémarré</summary>

Rien à faire : le site repart tout seul. Attends une minute.
</details>

<details>
<summary>Un lien de membre a fuité, ou un membre abuse</summary>

Ce n'est pas une panne : les autres membres le révoquent depuis le site, sous « Membres ».
Voir [fonctionnement.md](fonctionnement.md).
</details>

<details>
<summary>🤖 Demander à une IA de trouver la panne</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
Mon site Univpop marchait et ne marche plus.

Le décor :
- Univpop est un logiciel libre : https://github.com/chenillerapide-commits/univpop-code
- Le guide que je suis : https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.md
- Il s'installe sur un serveur Ubuntu 24.04 avec : sudo bash univpop-code/deploy/install.sh MON.ADRESSE "Nom" "Lieu"
- Sur le serveur : le code est dans /opt/univpop, les données dans /var/lib/univpop/data.sqlite, le service s'appelle « univpop » (systemd), nginx est devant, HTTPS vient de certbot.

Le but : le site s'ouvre de nouveau en https, sans rien perdre des données. Ne me fais jamais effacer /var/lib/univpop. Avant toute réparation, fais-moi faire une copie : sudo cp -a /var/lib/univpop /var/lib/univpop-copie. Si rien ne suffit, guide-moi pour revenir à une sauvegarde, comme l'explique le guide.

Comment m'aider :
- Je débute : une seule étape à la fois, avec exactement quoi cliquer ou quoi taper.
- Après chaque étape, attends que je te dise ce que je vois. Demande-moi de coller ce que l'écran affiche.
- Ne me demande jamais un mot de passe, ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ». Si j'en colle un par erreur, dis-moi de le remplacer.
- Reste sur la méthode du guide : ne me propose pas un autre logiciel ni une autre façon d'installer.
- Avant toute commande qui efface ou remplace quelque chose, préviens-moi et dis-moi comment en garder une copie.

Commence par me demander ce que je vois dans le navigateur, puis de coller ce qu'affichent ces trois commandes : « sudo systemctl status univpop --no-pager », « sudo journalctl -u univpop -n 30 --no-pager », « sudo nginx -t ».
```
</details>

## Changer quelque chose

<details>
<summary>Les lieux et les salles</summary>

Pas besoin du serveur : un·e admin les change depuis le calendrier du site.
</details>

<details>
<summary>Le nom de l'université</summary>

Avec le mot qui suit le `/` dans l'adresse du site (`saclay`), puis le nouveau nom :

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --rename-uni saclay "Paris-Saclay"
```

Seul le nom affiché change. L'adresse et tous les liens déjà donnés restent les mêmes.
</details>

<details>
<summary>L'adresse du site</summary>

Fais pointer la nouvelle adresse vers le serveur, puis relance l'installation et HTTPS avec elle :

```bash
sudo bash ~/univpop-code/deploy/install.sh nouvelle.adresse
```

```bash
sudo certbot --nginx --redirect -d nouvelle.adresse
```

Les liens des membres gardent leur fin : seul le début de l'adresse change.
</details>

<details>
<summary>De serveur</summary>

Sur l'ancien serveur :

```bash
sudo systemctl stop univpop
```

```bash
sudo tar -C /var/lib -czf ~/univpop.tar.gz univpop
```

Sur ton ordinateur, avec les adresses IP de l'ancien puis du nouveau :

```bash
scp ubuntu@203.0.113.7:univpop.tar.gz .
```

```bash
scp univpop.tar.gz ubuntu@203.0.113.8:
```

Sur le nouveau serveur, **avant** d'installer :

```bash
sudo tar -C /var/lib -xzf ~/univpop.tar.gz
```

Puis fais pointer l'adresse vers le nouveau serveur et suis le guide depuis l'étape 2. Tout est gardé : textes, cours, membres, lien propriétaire.
</details>

<details>
<summary>De propriétaire</summary>

Donne à la nouvelle personne l'accès au serveur chez l'hébergeur. Elle se fait un nouveau lien propriétaire
(« J'ai perdu le lien propriétaire », étape 4) : le tien ne marche plus.
</details>

<details>
<summary>Le code, parce que la constitution a changé</summary>

Voir la fin de [fonctionnement.md](fonctionnement.md).
</details>

<details>
<summary>Arrêter le site</summary>

Rapatrie une sauvegarde, puis supprime le serveur chez l'hébergeur. Si tu avais une adresse en univpop.fr, préviens pour qu'elle soit retirée.
</details>

## Lister les autres universités

La flèche à côté du nom de l'université ouvre la liste des autres.

<details>
<summary>Ajouter ou retirer une université de cette liste</summary>

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --link "Jussieu" https://univpop.fr/jussieu
```

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --unlink "Jussieu"
```
</details>
