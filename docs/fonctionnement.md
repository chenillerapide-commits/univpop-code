# Comment ça marche

*English: [how-it-works.md](how-it-works.md)*

Pas de compte. Chaque membre a un **lien personnel** : c'est son mot de passe.

## Qui fait quoi

| | |
|---|---|
| **Tout le monde** | Lit tout. Propose un cours, un groupe de travail, une idée. |
| **Admins** | Tiennent le calendrier : acceptent ou refusent ce qui est proposé. |
| **Coms** | Tiennent le mur : annonces, liens, comptes rendus, articles. |
| **Constituant·es** | Forment l'assemblée, qui seule change la constitution. |
| **Propriétaire** | Tient le serveur. Tape les premiers membres nommés par l'AG, applique les changements votés de la constitution. Ne vote pas. |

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

1. Fais ta copie du dépôt sur GitHub (« Fork ») et installe ton serveur depuis elle.
2. Change le code, publie-le sur ta copie (la licence le demande), puis lance `deploy/update.sh`.
3. Pour recevoir les nouveautés d'Univpop, fusionne-les dans ta copie.
