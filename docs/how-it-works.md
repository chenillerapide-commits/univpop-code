# How it works

*Français : [fonctionnement.md](fonctionnement.md)*

No accounts. Each member has a **personal link**: it is their password.

## Who does what

| | |
|---|---|
| **Everyone** | Reads everything. Proposes a class, a working group, an idea. |
| **Admins** | Keep the calendar: accept or refuse what is proposed. |
| **Coms** | Keep the wall: announcements, links, minutes, articles. |
| **Constituants** | Form the assembly, the only body that changes the constitution. |
| **Owner** | Keeps the server. Types in the first members named by the general assembly, applies the voted changes to the constitution. Does not vote. |

Nobody is both an admin and a com.

## Coming in and going out

- **In**: a member proposes a name, their group votes at the majority. The person gets a 12-digit number, valid 7 days, which gives them their link.
- **Out**: each group revokes its own at the majority. The admins remove a com with a third of them; the coms remove an admin with two thirds.
- **Constituants**: come in by a vote of the assembly, then of the admins and the coms. Go out by a vote of the admins and the coms.
- **Floor**: never fewer than 4 admins, 6 coms, 6 constituants. At that number, someone must come in before anyone leaves.

## Changing the constitution

1. A constituant proposes to change one article, or to add one.
2. The assembly votes: three quarters are needed.
3. The owner applies it. They may refuse only with a written reason, which everyone reads.

Each university has its own text, on its own server.

## When the new text asks the site to change

The site does not change its rules by itself: the code must then be changed.

1. Make your copy of the repository on GitHub ("Fork") and install your server from it.
2. Change the code, publish it on your copy (the licence requires it), then run `deploy/update.sh`.
3. To receive what is new in Univpop, merge it into your copy.
