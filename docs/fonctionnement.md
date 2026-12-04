# Comment ça marche

*English: [how-it-works.md](how-it-works.md)*

<details>
<summary><b>Je sais comment m'y prendre</b></summary>

| | | |
|---|---|---|
| Admins | calendrier | plancher 4 |
| Coms | mur | plancher 6 |
| Constituant·es | constitution | plancher 6 |
| Propriétaire | serveur | ne vote pas |

| | |
|---|---|
| Identité | lien personnel |
| Entrée admin, com | majorité de son groupe |
| Sortie admin, com | majorité de son groupe |
| Admins → retirer un com | 1/3 des admins |
| Coms → retirer un admin | 2/3 des coms |
| Entrée constituant·e | majorité de l'assemblée, puis des admins, puis des coms |
| Sortie constituant·e | majorité des admins et des coms |
| Code d'entrée | 12 chiffres, 7 jours, un seul usage |
| Changer la constitution | un article, 3/4 de l'assemblée |
| Application | propriétaire |
| Refus permis | impossible à implémenter, anonymat, loi |
| Changer le code | fork, AGPL-3.0, `NOTICE` gardé, `deploy/update.sh` |
</details>

Pas de compte. Chaque membre a un **lien personnel** : c'est son mot de passe.

## Qui fait quoi

| | |
|---|---|
| **Tout le monde** | Lit tout. Propose un cours, un groupe de travail, une idée. |
| **Admins** | Tiennent le calendrier : acceptent ou refusent ce qui est proposé. |
| **Coms** | Tiennent le mur : annonces, liens, comptes rendus, articles. |
| **Constituant·es** | Forment l'assemblée, qui seule change la constitution. |
| **Propriétaire** | Tient le serveur. Tape les premiers membres, applique les changements votés de la constitution. Ne vote pas. |

Personne n'est admin et com à la fois.

## Entrer et sortir

- **Entrer** : un membre propose un nom, son groupe vote à la majorité. La personne reçoit un numéro à 12 chiffres, valable 7 jours, qui lui donne son lien.
- **Sortir** : chaque groupe révoque les siens à la majorité. Les admins retirent un com à un tiers d'entre eux ; les coms retirent un admin aux deux tiers.
- **Constituant·es** : entrent par un vote de l'assemblée, puis des admins et des coms. Sortent par un vote des admins et des coms.
- **Plancher** : jamais moins de 4 admins, 6 coms, 6 constituant·es. À ce nombre, il faut faire entrer quelqu'un avant d'en sortir un.

## Changer la constitution

1. Un·e constituant·e propose de changer un article, ou d'en ajouter un.
2. L'assemblée vote : il faut les trois quarts.
3. Le propriétaire l'applique. Il ne peut refuser qu'avec une raison écrite, que tout le monde lit.

Chaque université a son propre texte, sur son propre serveur.

## Quand le nouveau texte demande que le site change

Le site ne change pas ses règles tout seul : il faut alors changer le code.

1. Fais ta copie du dépôt sur GitHub (« Fork »). Sur le serveur : `git -C ~/univpop-code remote set-url origin https://github.com/TON-COMPTE/univpop-code`
2. Change le code, publie-le sur ta copie (la licence le demande), puis lance `deploy/update.sh`.
3. Pour recevoir les nouveautés d'Univpop, fusionne-les dans ta copie.

<details>
<summary>🤖 Faire le changement avec une IA</summary>

Copie tout ce bloc dans une conversation avec une IA (Claude, ChatGPT, Le Chat…). **N'y colle jamais un mot de passe ni le lien propriétaire.**

```text
L'assemblée de mon université populaire a voté un changement de sa constitution, et le site Univpop que j'héberge doit changer son comportement pour le suivre. Je ne sais pas programmer.

Le décor :
- Le code est public : https://github.com/chenillerapide-commits/univpop-code. Lis docs/reference.md (tout le fonctionnement), puis server.py (toutes les règles), index.html et calendrier.html (les deux pages).
- Python 3, bibliothèque standard seulement, une base SQLite. Les tests : python3 -m unittest
- Licence AGPL 3.0 : je dois publier ma version modifiée, et garder le fichier NOTICE et le crédit de l'auteur.
- J'ai ma copie du dépôt sur GitHub (« fork ») et mon serveur s'installe depuis elle avec deploy/update.sh.

Le but : le site applique la nouvelle règle, les tests passent (avec un test nouveau pour cette règle), le changement est publié sur ma copie GitHub et installé sur mon serveur.

Comment m'aider :
- Commence par me demander le texte voté, mot pour mot, et l'adresse de ma copie GitHub.
- Dis-moi d'abord, en mots simples, ce que tu comptes changer et ce que ça change pour les gens. Attends mon accord.
- Change le moins possible. Ne touche à aucune autre règle.
- Guide-moi une étape à la fois, avec exactement quoi cliquer ou taper, et attends ce que je vois.
- Ne me demande jamais un mot de passe ni un lien qui contient « #owner= », « #admin= », « #com= » ou « #const= ».
- Avant d'installer sur le serveur, fais-moi faire une sauvegarde.
```
</details>
