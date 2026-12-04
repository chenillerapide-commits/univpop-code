# How it works

*Français : [fonctionnement.md](fonctionnement.md)*

<details>
<summary><b>I know what I am doing</b></summary>

| | | |
|---|---|---|
| Admins | calendar | floor 4 |
| Coms | wall | floor 6 |
| Constituants | constitution | floor 6 |
| Owner | server | does not vote |

| | |
|---|---|
| Identity | personal link |
| Admin, com in | majority of their group |
| Admin, com out | majority of their group |
| Admins → remove a com | 1/3 of the admins |
| Coms → remove an admin | 2/3 of the coms |
| Constituant in | majority of the assembly, then of the admins, then of the coms |
| Constituant out | majority of the admins and of the coms |
| Entry code | 12 digits, 7 days, single use |
| Changing the constitution | one article, 3/4 of the assembly |
| Applied by | owner |
| Refusal allowed | impossible to implement, anonymity, law |
| Changing the code | fork, AGPL-3.0, `NOTICE` kept, `deploy/update.sh` |
</details>

No accounts. Each member has a **personal link**: it is their password.

## Who does what

| | |
|---|---|
| **Everyone** | Reads everything. Proposes a class, a working group, an idea. |
| **Admins** | Keep the calendar: accept or refuse what is proposed. |
| **Coms** | Keep the wall: announcements, links, minutes, articles. |
| **Constituants** | Form the assembly, the only body that changes the constitution. |
| **Owner** | Keeps the server. Types in the first members, applies the voted changes to the constitution. Does not vote. |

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

1. Make your copy of the repository on GitHub ("Fork"). On the server: `git -C ~/univpop-site remote set-url origin https://github.com/YOUR-ACCOUNT/univpop-site`
2. Change the code, publish it on your copy (the licence requires it), then run `deploy/update.sh`.
3. To receive what is new in Univpop, merge it into your copy.

<details>
<summary>🤖 Make the change with an AI</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
The assembly of my université populaire voted a change to its constitution, and the Univpop site I host must change how it behaves to follow it. I cannot program.

The setting:
- The code is public: https://github.com/chenillerapide-commits/univpop-site. Read docs/reference.md (how everything works), then server.py (all the rules), index.html and calendrier.html (the two pages).
- Python 3, standard library only, one SQLite database. The tests: python3 -m unittest
- AGPL 3.0 licence: I must publish my changed version, and keep the NOTICE file and the author's credit.
- I have my copy of the repository on GitHub (a "fork") and my server installs from it with deploy/update.sh.

The goal: the site applies the new rule, the tests pass (with a new test for that rule), the change is published on my GitHub copy and installed on my server.

How to help me:
- Start by asking me for the voted text, word for word, and the address of my GitHub copy.
- First tell me, in plain words, what you intend to change and what it changes for people. Wait for my agreement.
- Change as little as possible. Touch no other rule.
- Guide me one step at a time, with exactly what to click or type, and wait for what I see.
- Never ask me for a password or a link containing "#owner=", "#admin=", "#com=" or "#const=".
- Before installing on the server, have me make a backup.
```
</details>
