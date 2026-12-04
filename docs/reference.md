# Univpop: reference

Everything the site does and how, for whoever reads or changes the code. To install it, see [guide.en.md](guide.en.md).

The site of the universités populaires. Each university has its own page (`univpop.fr/jussieu`), with four tabs:

- **À la une**: a wall of what its coms post (announcements, comptes rendus of the AGs, articles) and of the
  links to what lives elsewhere (Instagram pages…). This is what opens first.
- **Calendrier**: the classes of the week. Anyone can propose to add, change or remove a class; an admin agrees.
- **Ressources**: everything that is on the wall as plain lists, and a search.
- **Idées**: the box of ideas, see below.
- Beside the name of the university, an arrow opens the list of the others (their wall, or their calendar from the
  calendar).
- **Constitution**: the constitution of the university, and the assembly that changes it. It has no tab: it is the
  last line of « Ressources » (shown when nothing is searched), and on its page « Ressources » is the tab lit.
  On a narrow phone the row of tabs slides; the magnifier stays at its right end.
  On a touch screen, on both pages, a tap that lands on nothing goes to the nearest control within 16 px
  (`NEAR`): tap areas are wider than what is drawn, and a tap right on something is never moved.

One server, one database. Two kinds of members, each with a personal link: the **coms** keep the wall, the **admins**
keep the calendar. The rules are in [CONSTITUTION.md](../CONSTITUTION.md), in French, for the people of the universities.
Each university is a city of its own (article 6): it has its own **assembly** (`/jussieu/assemblee`), the only body that
may change its constitution, and nothing that happens in one university has any effect in another.

No dependency beyond Python 3.9+. Nothing is loaded from another site.

- `server.py` — the server and all the rules; data in one SQLite file, the PDFs in a folder beside it
- `index.html` — the wall, the lists, one text, the page of a university's assembly, the owner's screen
- `calendrier.html` — the calendar
- `fonts/` — the two typefaces (open licence, see `fonts/LICENCE.txt`)
- `import_linktree.py` — copies a Linktree page to a wall, once: its links and its PDFs
- `test_server.py` (the calendar), `test_wall.py` (the wall, and what joins the two), `test_assembly.py`,
  `test_linktree.py` — automated tests
- `deploy/` — files for a Linux server

## Run it

```bash
python3 server.py --port 8000 --db data.sqlite
```

The first start prints the **owner link** once (`…/#owner=…`). Keep it secret.
The first members of a university are typed in on the owner's screen, to give each a link: as many admins and coms as were named, and the
first six constituants. It shows the requests of other universités populaires,
and applies or refuses each change an assembly voted. It opens no university: an update does (see below). It does not vote. Lost it? Restart once with `--reset-owner` to get a new one.

While there is a single university, the site's address opens it directly.

## Servers of their own

A university can run on its own server, at an address the keeper of the domain points to it (`saclay.univpop.fr`:
one DNS line of type A, at the registrar, towards that server's IP address). Nothing passes through this server.
The guides for those who install are in `docs/` (French and English).

- **A new site starts with the named university**: `deploy/install.sh saclay.univpop.fr "Saclay" "MaPS" "Pelouse"`
  (`--new-uni` on a database that does not exist yet). Without a name it starts with the example, Jussieu.
- **`deploy/update.sh`**: fetches the new version (`git pull`), installs it, restarts. The address is read from nginx.
- **`--link "Saclay" https://saclay.univpop.fr`**: lists a university that lives elsewhere, in the arrow beside the
  name and on the home page. `--unlink "Saclay"` takes it off. https only. No restart needed.
- **Moving a university to its own server**, with everything it has:
  1. `--export-uni saclay /tmp/saclay.sqlite` writes it alone to a new database (and its PDFs in `saclay.files/`).
     Nothing of the other universities is in that file, and it has no owner.
  2. On the new server, before installing, that file goes to `/var/lib/univpop/data.sqlite` (and the folder to
     `data.files/`). The install keeps it and prints a new owner link. Numbers and members' links stay what they
     were: only the start of the address changes.
  3. Here, `--moved saclay https://saclay.univpop.fr` then `sudo systemctl restart univpop`: its pages send people
     to the same page over there, it stays in the list, and nothing of it is read or changed here any more
     (its data stays in this database). `--moved saclay` alone brings it back.
- **`--rename-uni saclay "Paris-Saclay"`**: changes the name the pages show. The address (`/saclay`) and every link stay.
- `--init` opens the database, brings it up to date, prints the owner link if it has none, and stops.

## Addresses

- `/jussieu`: the wall. `/jussieu?liste`: the plain lists. `?annonce`, `?lien`, `?cr`, `?article`: one list only.
  `?cr&g=AGs étudiantes`: one group of that list only.
- `/jussieu/calendrier`: the calendar.
- `/jussieu/12`: one text. Numbers are never given twice: an old address never shows a newer text.
  A compte rendu or article that is only a link, or only a PDF, sends people straight to it.
- `/jussieu/12.pdf`: the PDF of n° 12, if it has one. Always the one that is online now.
- `/jussieu?groupes`: the working groups (the tab « Groupes »).
- `/jussieu?qr`: a poster with the page's address as a QR code, to print (the QR icon beside the name, at the top of the page).
- `/jussieu/cours/12`: one class, in the calendar. `/jussieu/calendrier.ics`, `/jussieu/cours/12.ics`: as calendar files.
- `/jussieu/assemblee`: its assembly, and the names of all its members. `/jussieu/assemblee?constitution`: its constitution to read.

Shared in a chat app, an address shows the right title and the first words of the text.

The same header and the same three tabs are on top of every page. On the calendar they scroll away and the
calendar's own header (month, week, days) stays.

## Who can do what

- **Anyone**: read everything, the names of the members included (article 4). In the calendar: propose to add, change or
  remove a class (see below). On the wall: nothing else.
- **Com** (personal link `…/jussieu#com=…`, valid for that university only): the wall.
  Add with the red `+`, change or delete with the pencil on each block or line, the trash, the journal.
  In the calendar a com is anyone.
- **Admin** (personal link `…/jussieu#admin=…`): the calendar.
  Accept or refuse what is waiting, undo any change from the history (one admin is enough, no vote),
  see the optional name of whoever proposed a change, add, remove or pause a room.
  An admin's own change needs no second agreement: it is in the calendar at once.
  On the wall an admin posts nothing; they read its journal.
- **Nobody is both.** The site only knows names: it refuses a name the other kind already has, the rest is for the voters.
- **Each kind chooses its own.** A com proposes a com and the coms vote; an admin proposes an admin and the admins vote.
  Each kind revokes one of its own the same way. More than half of those in place; proposing counts as voting for.
  One alone is a majority; two must both agree.
- **Each kind can remove one of the other**:
  - the admins remove a com with a third of them, rounded up (1 of 3, 2 of 4, 4 of 10);
  - the coms remove an admin with two thirds of them, rounded up (2 of 3, 4 of 6, 7 of 10).
  - There is no fewest number of voices: with three admins or fewer, one of them alone removes a com.
  - A vote closes when its count is reached, or can no longer be.
- **A kind never shrinks below its floor: 4 admins, 6 coms.** At that number or under it, nobody of that kind is
  revoked, by anyone, not even at their own request. So a stolen link in a group at its floor is cut in two steps:
  elect someone first, then revoke. A revocation already asked falls when the group reaches its floor.
- **Retours.** A notepad for the admins and the coms of a university (the admins': a tab of
  Propositions; the coms': under « Membres »): each adds lines there, what should
  change or be added on the site (a thousand letters a line). They all read it, with who wrote each line.
  The owner, on the owner page, strikes a line through once it is done (« Fait », again to take it back):
  it stays on the notepad, struck through. « Effacer » removes it (`POST /api/u/<uni>/retours`,
  `POST /api/owner/retours/<id>` with `{"op": "done" | "undo" | "erase"}`).
- All of this is under « Membres » (bottom bar of « À la une »; for the admins also Propositions → Admins).
  « Révoquer » is only shown where it can be asked.
- A link is a password: whoever has it is that member. Only its hash is stored.
- **Nobody makes a link for someone else.** The member who proposes a name gets a number of 12 digits, shown once,
  and sends it to that person. The person types it at `…/jussieu?code`: the link is made there, on their
  own device, and shown to them once. So whoever proposed never holds the new link, and has nothing to delete.
  - The number works once, for 7 days, in its university only. Used a second time, it gives nothing:
    if the person says « my number does not work » and the screen says « code utilisé », someone else took it
    (vote against, or « Révoquer »).
  - Someone is in place once the vote is won **and** the number is used. Until then they are listed
    (« code non utilisé ») but do not count in the majority, so a number that is never used blocks nothing.
  - Ten wrong numbers from one internet address, and that address waits an hour.
  - Those typed in on the owner's screen get a link directly: the owner holds the server anyway.

### The assembly

One in each university (article 3). Only it changes the constitution of that university. Its constituants, the admins
and the coms who vote on them, and the text itself are those of that university alone: a link, a number or a vote
of one university is nothing in another.

- **Page**: reached from the end of « Ressources », with two views. « Constitution »
  (`/jussieu/assemblee?constitution`): the text. « Assemblée » (`/jussieu/assemblee`): what is proposed, how each vote
  stands, and the names of the constituants, the admins and the coms in place. Anyone reads all of it.
- **The text**: every university starts from `CONSTITUTION.md`. Once its assembly has changed an article, the
  university has its own copy, kept in the database, and no longer follows that file.
- **Where the constitution is found**: the last line of « Ressources », and printed in full at the end of « Membres » (on the wall's side).
- **Constituant** (personal link `…/jussieu/assemblee#const=…`): 6 at least, no most. Someone may be a constituant
  and also an admin or a com: they then have two links, one for each.
- **The first six** are typed in on the owner's screen, and none after.
  Under six, the assembly decides nothing.
- **Coming in**, in two steps. A constituant proposes a name and gets the usual number to pass on (typed at
  `…/jussieu/assemblee?code`). The assembly votes, at the majority. Then the admins and the coms of the university
  vote, each kind on its own at the majority: this vote is under « Membres ».
  Both kinds must accept. A proposed person already holds one of the twelve seats.
- **Going out**: the constituants never put each other out. An admin or a com asks (« Révoquer », under « Membres »),
  and the admins and the coms decide, each kind at the majority. **At six nobody leaves**: someone must come in first.
- **Changing the text**: one article at a time. A constituant chooses the article to change, or « Nouvel article »
  to add one, and writes the change in words. It passes with three quarters of the constituants, rounded up
  (5 of 6, 6 of 8, 8 of 10, 9 of 12). The articles are the `## ` titles of the text, in order.
- **Applying**: a voted change appears on the owner's screen, under its university. « Appliquer » writes it into the
  constitution of that university: the article is replaced by the voted text, or a new one is added at the end.
  The site changes no other rule by itself: when the new text asks the site to behave differently, the owner changes
  the code too. Or the owner refuses, which the site only accepts with a reason (impossible to implement, a threat
  to anonymity, or against the law: article 7). Everyone reads the result, and the reason, on the assembly's page.

## The wall

Four kinds of things, all added by coms:

- **Annonces**: a short message (the next AG, for example). It can have a few details, a link, a PDF, and a
  last day: after that day readers no longer see it.
- **Liens**: a name and an address. *Instagram* (typing `@compte` is enough) or *Autre*: any other site.
  A link to an address of this very site (the calendar, for example) opens in the same tab.
- **Comptes rendus**: a title, a date, and at least one of: a text typed on the site, a PDF, a link to where it
  is (pad, drive…).
- **Articles**: the same, plus a source or an author.

A compte rendu or an article can be put in a **rubrique** (« AGs étudiantes », « AGs du personnel »): a name typed
in the form, or one tap on a rubrique that exists already. Nothing else creates or removes a rubrique: it exists
as long as something is in it.

Each one has an **importance**, a number from 0 to 5 chosen by the com (2 when none is chosen).

The front page (« À la une ») is a wall of cubes and rectangles. Every post and every link is one block,
treated the same way; nothing ever leaves the wall. A block with a text opens it; a block that is only
a link goes straight out (it shows `↗`); a block that is only a PDF opens the PDF in another tab (it shows `PDF`).
An announcement shows its details on its block.

The next six classes of the calendar are on the wall too, as green blocks among the others (day and time, then place and room, in big above the name;
a touch opens the calendar). Nobody posts them: they come from the calendar and leave once they are over.

It is laid out so that the most is seen without scrolling, and the rest is found in the fewest taps:

- **The importance is not shown to readers.** A com sees it on each block, a number in a square on the
  top right, to understand why a block sits where it does.
- **Where a block sits**: a strict order. Every 5 comes before every 4, and so on down to 0. Among blocks
  of one importance, the most recent is first. The next classes are placed one after each importance.
- **How big a block is**: the length of its title, and chance. Importance does not change the size.
  A short title gets a strip or a cube.
- **On a phone** (under 560 px) the wall is set another way (`packSm`): six thin columns, a block two, three,
  four or six of them wide and exactly as tall as its title needs at a size that reads well (15 px at least;
  the shorter the title, the bigger). Blocks go in bands, in the strict order: side by side, or a tall one
  beside two stacked. Of all the ways to cut the list into bands, the one with the least empty space wins.
  Where a block must be taller than its title, the first words of its text fill it. Nothing is measured on
  the page: the widths of the capitals are in the code, so the wall is the same before the font arrives.
  The last blocks grow to make the bottom edge straight.
- **Its colour is its kind**: black for an announcement, red for a compte rendu, teal for an article,
  paper for a link, plum for Instagram. The lists use the same colours.
- The wall comes 30 blocks at a time on a phone (60 on a computer); « Suite » adds the next ones.
- Chance is tied to the item, not to the visit: the wall is the same for everyone and does not move between two visits.

All of this is in `index.html`, under « the wall » (`rank`, `shapes`, `pack`).

### Ressources: the plain lists, and the search

The third tab lists everything plainly: links first (Instagram, then the rest), then comptes rendus,
articles and announcements, newest first, with a choice at the top to see one list only.

When a list has rubriques, it is split under their names, the biggest first, and what has none comes last
under « Autres ». With one list chosen, its rubriques (when it has two or more) are in the bar at the bottom
of the screen, like Calendrier and Propositions in the calendar: a tap shows that one alone, a second tap
shows them all again. More rubriques than fit: the bar slides sideways. For a com the `+` is in that bar
too, between the two rubriques when there are two; « Page » and « Membres » are in the bar of the other screens.

The field at the top looks for words everywhere: names, sources, rubriques, addresses, and inside the texts
(not inside the PDFs).
Capitals and accents do not matter; with several words, all of them must be there. What is found inside a
text is quoted around the word. The magnifier next to the tabs leads there from anywhere.

The interface has no explanation text, so the rules of a text are only written here: a blank line starts
a new paragraph, a line that begins with `#` becomes a heading, and addresses become links.
Nothing else is interpreted: what is typed is shown as text.

What was added since a reader's last visit is marked « nouveau ».

What a com types in a form is kept on their device until it is saved: a sheet closed by mistake or a
reloaded page loses nothing. If two coms change the same text at the same time, the second one is refused
and keeps their form open, so nothing is overwritten silently.

### PDFs

In the form, « PDF → Choisir » sends the file at once; the item then keeps it when it is saved.
One PDF per item, 10 Mo at most, 500 Mo for a whole university.

- The site holds the file itself (`/var/lib/univpop/data.files/` on the server): nothing depends on another site.
- Its address is the item's number (`/jussieu/12.pdf`). Replacing the PDF keeps the address.
- In the trash, the PDF is no longer given to anyone. « Effacer » removes the file from the server.
- A replaced PDF is kept 30 days, like the older versions of a text, so that the change can be undone.

The logo (a « U » on the black and red of the header) is drawn in each page for the browser's tab, and is `icon.png`
for a phone's home screen.

## The note of each update

`maj/maj.json` says what the last update brought (an `id`, a title, and for each thing its name, where it is, a few
lines and the pictures beside it in `maj/`). The wall and the calendar show it to each admin and each com once per device, in a sheet, the
first time they open either page after the update: the browser remembers the `id` it has shown. A new update gets a new
`id`, new lines and new pictures, written with it; the pictures of the one before are removed.

`maj/annonce.json` is a piece of news for everyone, members or not: `{"id", "uni", "text"}`. The wall and the
calendar of that university show the text once per device, in big letters, with « Fermer ». A new `id` shows a
new one; `{}` shows nothing.

« Nous contacter », at the top of « Ressources », gives where to write to that university: a mail address, an @name or
a link, never a phone number. Its admins set it (Propositions → Admins → « Contact »); empty, nothing is shown. Who
proposes a change to the calendar reads it under the number of their proposal.
« Code source », under « Constitution » at its end, opens the public code of the site (`SRC`).

## The calendar

Anyone proposes a change; it takes effect with an admin's agreement (article 1). Each proposal gets a number and
stays in the history. A change made with an admin's link has that agreement already: it is online at once.
(Calendars used to have an « open » mode where anyone's change applied at once. It is gone; the changes made that
way stay in the history, marked « en ligne ».)

An admin can correct what waits before accepting it: « Modifier », in the proposal, opens it in the form, and
« Accepter » there puts it online as corrected (`POST …/proposals/<n>/decide`, `{"ok": true, "data": {…}}`). The
history then says « acceptée · modifiée »; what was proposed is kept beside what went online (`proposals.orig`).
A deletion has nothing to correct.

The calendar adds one row of its own, the days, with an arrow at each end for the week before and the week
after. The two views are two buttons beside the « Calendrier » tab. This month is not written anywhere; another
month is, once, in three small letters under the left arrow. Each day of that row shows how many classes it has.
On a phone, a swipe across the list also changes week.

- **Semaine**: opens on today, with no past day above it, and never ends: more days come as you scroll, and
  the row of days follows the week at the top. The arrows and the days of that row jump there (past days only
  when asked for). Each day opens with a black band (red for today) that stays under the header while that
  day's classes scroll.
- **Tableau**: one day in one place. Choose the place (Atrium, Amphi…; no choice is shown when there is
  only one), and its rooms stand side by side with time going down, from 9 h to 22 h (wider only on a day with a class before or after); it opens at 9 h, and again at 9 h for each other day. A class is a block; an empty cell is a button that opens the form with
  that day, time, place and room already filled in. Classes outside the known places are under « Ailleurs ».

The columns are the place's rooms from the admins' list, plus any other room used that day. The same
rooms are offered as buttons in the form, crossed out when another class already has the room at that time.

Any admin keeps that list under Propositions → Admins → « Salles », one action at a time, no vote:

- **Ajouter**: choose the place, type the room (`249`, or several: `249, 251`).
- **Supprimer**: the room leaves the list. Asks twice.
- **Pause** / **Reprendre**: a paused room stays on the list but cannot be picked: its button in the
  form is struck out, and its column is only shown, hatched, on days when classes are already in it.

- **Permanence**: that room becomes a permanence room, where tutors are there for whoever comes by (as
  many rooms as needed; the same button ends it). The Tableau takes those rooms out of their place's
  columns and shows them apart, at the right, whatever the place chosen, each wide enough for several
  permanences at once, with who holds each. In the form, a class of the type « Permanence » is offered
  those rooms and nothing else; a cell of such a room opens the form with that type and that room. The
  classes already in a room are untouched when it becomes a permanence room, and when it stops being one.

Removing or pausing a room never touches the classes already planned there. The pause is enforced by
the page, not by the server.
Until an admin saves a list, the numbered rooms already used by classes stand in for it, and one
button saves them all as the list.

The coloured band of a class tells what it is: an AG yellow, a tutorat blue, a permanence
green, any other type red; black when no type is given.

Besides its name, day, time, place, room, speaker, contact and notes, a class can say its type
(cours, débat, atelier, tutorat, permanence, activité, AG) and the equipment it asks for. Indoors or outdoors
(`inout`) is no longer asked: a class that says it keeps it, and shows it when opened. Several choices are stored as one text, separated by commas: `"Cours, Débat"`. A type
chosen before the list changed (conférence) stays on its class.

The places (« Atrium », « Amphi ») are kept by the admins, like the rooms: Propositions → Admins →
Lieux. Any admin adds one or removes one (`POST /api/u/<uni>/places`, `{"op": "add" | "remove",
"place": "…"}`, forty at most). A class keeps the place it was given, as a text: it is listed under a
place of the same name as soon as there is one, whatever the capitals or the apostrophe, and under
« Ailleurs » again once that place is removed; the rooms of a removed place leave the list of rooms
with it. « Renommer » (`{"op": "rename", "place": "…", "to": "…"}`) writes the new name everywhere
the old one was: on its classes, in its rooms, and in the history of changes, so that a change taken
back later puts the class back in the place as it is called now. A place typed under « Autre » by more than one class is offered to the admins, with its
number of classes: one tap makes it a place. Wherever a place is chosen, the most used come first (by
classes to come, then by all classes): the form shows the first five and the others behind « + n »,
and the Tableau only shows the places that have a class that day, the busiest first and open (a day
with nothing: the most used place alone, to tap an hour in). Within a place, the rooms with a class that day
come first. An admin sees on each class the contact written on it, or else the one its proposer left.

How many people were at a class: an admin opens the class, types the number under « Présent·es » and taps
« Noter » (`POST /api/u/<uni>/classes/<id>/count`, `{"n": 23}`; an emptied field, `{"n": null}`, takes it
back). Everyone reads it when opening the class. It is a number and nothing about who came; it is kept beside
the class, not in it, so it is not a change to the calendar and leaves no line in the history.

« Salle à confirmer » (`tbc`): the room is asked for and not obtained yet. The class is in the
calendar and says so beside its room; an admin unticks it once the room is theirs.

Who proposes a change leaves a way to be reached (a mail, a phone number, an @name or an address such as
t.me/name, said their own way: the page and the server refuse a text with none of these in it), which only the admins read. The form asks for one contact, once: an admin's own
change needs none, and what they type there is kept with the class instead. It is erased thirty days after the
class (`KEEP_CONTACT` in `server.py`), for the changes made since this rule: what was written before
stays as it is.

The contact is for the admins: the server sends it to nobody else, in the calendar or in the history.
Someone who is not an admin never reads it, and their form no longer asks for it (their own contact
goes with their proposal); when they change a class, the contact already there is kept.

The magnifier of the calendar searches its classes (name, who gives it, place, room, notes), those to come first. An
admin reads on a class who accepted its last change. On the notepad « Retours », a line the owner marked done is
struck through and tagged « Fait ».

**What leaves the calendar.** A class has its own address, `/jussieu/cours/12`: the calendar, opened on it, with a
title and a description that say what, when and where, for the preview chat apps show. « Partager », on an opened
class, hands that address to the phone's own sheet, or copies it. « Agenda » gives the class as a calendar file
(`/jussieu/cours/12.ics`). The third button beside « Semaine » and « Tableau » opens « S'abonner » (the phone's
calendar follows `/jussieu/calendrier.ics`: every class from a month ago on) and « Télécharger ». The files hold what
everyone reads of a class, never its contact.

## When things go wrong

### On the wall

Everything a com does there is in **Membres → Journal** (bottom bar of « À la une »): who added, changed, deleted, when.
The admins read it too; only a com undoes.

- **Something was deleted.** *Membres → Corbeille → Remettre*. It waits there 30 days, then is gone.
- **A text was spoiled.** *Membres → Journal*, find the change, *Annuler*: the text goes back to what it was
  just before that change. The versions needed for this are kept 30 days.
- **Something must disappear for good, now** (a name, a mistake). Delete it, then *Corbeille → Effacer*.
  It also removes its older versions, its PDF and its title from the journal. Backups still hold them for up to 15 days.

### In the calendar

Nothing reaches the calendar without an admin. What can still go wrong is an admin's mistake, or an admin's link
in the wrong hands. From the lightest to the heaviest.

**1. One class was spoiled.** Any admin: *Propositions* → *Acceptées* → open the change → *Annuler ce changement*.

**2. Many changes must go** (a link was stolen and used). Any admin, alone, no vote, from a phone:

1. *Propositions* → *Acceptées*: find the first abusive change and note its number.
2. *Propositions* → *Admins*: *Annuler tout à partir du changement n°…*. Every change from that number on is undone,
   newest first, and the calendar is back exactly as it was just before. Honest changes made after that number
   are undone too: redo them by hand.
3. Revoke the stolen link (« Membres »).

### Both

**A link has leaked, or a member turned bad.** *Membres* → *Révoquer* next to their name.
- Their own kind: the link dies as soon as more than half of them have voted.
- A group at its floor (4 admins, 6 coms) revokes nobody: elect someone first. So keep one more than the floor.
- The other kind, when their own does nothing: four admins for a com, six coms for an admin (see above).
Then undo what was done, as above.

**Admins cannot fix it** (most links lost or in bad hands, or data damaged). Only someone with access
to the server can. A copy of everything is saved every 6 hours and kept 15 days:

```bash
ls /var/lib/univpop/backups/                      # pick the last good one
```

```bash
sudo systemctl stop univpop
```

```bash
sudo cp /var/lib/univpop/data.sqlite /var/lib/univpop/data-broken.sqlite
```

```bash
sudo -u univpop cp /var/lib/univpop/backups/calendrier-YYYYMMDD-HHMMSS.sqlite /var/lib/univpop/data.sqlite
```

```bash
sudo -u univpop cp -r /var/lib/univpop/backups/pdf/. /var/lib/univpop/data.files/   # the PDFs that copy points to
```

```bash
sudo systemctl start univpop
```

The last `cp` only matters when PDFs were erased since that copy (it says "No such file" when there is no PDF at all).

The links come back as they were at that moment. To start a kind over from nothing instead, see
`--reset-owner` above; the owner link then types in the members again.

**Someone floods the site.** One machine asking for pages without end once took every connection the web server
had: everyone else was cut off. Four things now stand in the way, all put in place by the installer:
- what everyone reads is answered by the web server itself for two seconds (`deploy/nginx-cache.conf`): a thousand
  people asking for the same page cost the site one answer. Never what a member reads with their link, never a
  change; and a page that has just changed something asks for a fresh answer (`?_=…`), so nobody waits to see it.
  While the site restarts, readers keep what was there a moment ago;
- the web server takes 4 096 connections at once per processor core instead of 768;
- the firewall refuses the new connections of an address that already holds 1 000 (`deploy/shield.py`), and nginx
  serves 200 requests at once per address at most (`deploy/nginx-shield.conf`). A campus or a phone network can sit
  behind a single address: these limits stay far above a real crowd;
- an address can be refused altogether, restarts included:

```bash
sudo univpop-shield --block 203.0.113.7     # --unblock to answer it again; the list is /etc/univpop/blocked
```

To see who is asking the most, biggest first (the number of requests, then the address). **These addresses are
kept two days, no longer** (today's file and yesterday's): the installer sets it, because the list of who opened
the site is the most sensitive thing on the machine.

```bash
sudo awk '{print $1}' /var/log/nginx/access.log | sort | uniq -c | sort -rn | head -5
```

As installed, only the web ports are concerned: a mistake here cannot lock you out of SSH. Asked to
(`sudo univpop-shield --shut`, **not done by the installer**), the same firewall also shuts every other door of the
machine: from outside, only SSH and the web are then answered (and ping). SSH is let in by its very first rule, on
port 22 and on whatever port `sshd` says it listens on. Do it with a second SSH window open, and check that a new
connection still gets in before closing it; `sudo univpop-shield --open` leaves the other ports as they were.
`sudo univpop-shield --test` checks on a spare port that the machine really cuts past the limit. Many machines at
once are another matter: that is for the host's own protection (OVH's anti-DDoS).

**The server itself.** SSH opens with a key only (`/etc/ssh/sshd_config.d/00-univpop.conf`: no password, no root).
Lost the key: OVH's rescue mode gets back in. Security updates install themselves (`unattended-upgrades`), and a
browser that came once by HTTPS never tries without it again (`Strict-Transport-Security`, six months).

**What nobody can do**: read the admin links (only their fingerprints are stored), or see who made an
change beyond the contact they chose to leave (no address is recorded).

## The working groups

`/jussieu?groupes` (the tab « Groupes ») lists the groupes de travail of a university. Each has a name, a
description and a contact, and may say what it is looking for (« On cherche »), where its documents are, and whether it is « ouvert », « complet » or « terminé ».
The date of its last change is shown under it. Open ones come first, the last changed before the others.

- **Anyone** proposes a group (« Proposer un groupe »). It waits for an admin.
  The page then shows **the link of the group, once**: `/jussieu?groupes#groupe=…`. The browser that proposed it
  keeps it; passed on to others of the group, it lets them change it too.
- **An admin** (not a com) sees the groups that wait on that same tab, with their number beside « Groupes » on
  every page, and accepts or refuses each. Refused, nothing is kept of it. A group an admin adds is online at once.
- **Whoever holds the link** changes the group or removes it, and the change is online at once, with no second check.
- **An admin** can change or remove any group, and make a new link for one that lost its own (« Modifier » →
  « Nouveau lien »): the old link then opens nothing.

The contact is whatever the group wrote, **shown to everyone**: it is the one place of the site where a phone
number or an email can appear, if a group chooses to give one. Only the fingerprint of a link is stored.
In the code they are called « teams » (`teams` table, `/api/u/<uni>/teams`): « group » already names the
heading of a compte rendu.

## The box of ideas

`/jussieu?idees`, the tab « Idées »: subjects people would like a class about, one line each (140 characters, never a
contact). Anyone proposes one; it waits for an admin, who accepts or erases it (an admin's own is online at once; the
tab shows admins how many wait). Anyone says they would come with the arrow: one is added to the number, the device
remembers it, and nothing about who is kept (one internet address gives one subject 60 votes a day at most). The most
asked come first. « Donner ce cours » opens the calendar's form with the subject as its name: whoever can give it
proposes the class, as any class. An admin erases a subject once its class is given.

## Figures

`/jussieu?stats` (the tab « Stats ») shows numbers and nothing about anyone: the classes that happened
and those to come, their hours, the classes of each day, of each type and of each place, what the wall
holds, the changes proposed each day, and the visitors of each day (`GET /api/u/<uni>/stats`). It is made of
blocks of colour, as the wall is: each chart is one series named by its title, as wide and as tall as
its block allows, so a colour is the look of a block and never the only thing that tells two numbers
apart.

« Meilleurs admins », « par activité », ranks the admins in place by the changes each one accepted,
refused, took back or made themselves. Their names are the ones everyone reads already (article 4);
who is no longer in place is no longer listed, and the coms are not in it.

Visitors are counted without knowing them. A browser remembers, on the device, the last day it was
counted; the first time it opens a page of the university on another day, it tells the server so, and
whether it is its first time ever. The server adds one to the number of that day (table `visits`:
university, day, visitors, new ones), and keeps neither address nor identifier. A browser that
remembers nothing (a private window) is not counted. One internet address is counted `VISITS_MAX`
times a day at most. The count starts the day this version is installed.

The days from before the count can be written by hand, from numbers read elsewhere (the web server's
log), on the server:

```
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --visits jussieu 2026-11-13=1230 2026-11-14=770
```

A day keeps the larger of the two numbers, so nothing counted here is lowered and the command can be
run again. Those numbers are internet addresses, not browsers. The tile « visiteurs » is the number
of today alone; the chart has the other days.

## Another université populaire

A blue line above the header of a wall and of the list of universities, « Univpop est devenu open source ! »,
leads to the public repository, where the guide is. `/?nouvelle` (linked from `docs/rejoindre.md`) is a form: the name of the university, its places, the address it wants
(`saclay`), the IP address of its server when it runs one (IPv4, reachable from the internet), a way to be
reached, a message. Nothing is created. The request is kept for the owner only, who reads it on the
owner link (« Demandes »), answers by their own means, and erases it, contact included. The server
sends no mail: the owner sees a request when opening the owner link. Each request comes with what the owner needs,
ready to copy: with a server of its own, the DNS line (« Nom », « IP »), the answer to send (« Réponse ») and « Lister », which
adds it to the universities that live elsewhere (`POST /api/owner/links` with `{"name", "url"}`, or `{"name", "op": "remove"}`:
« Retirer », under « Ailleurs »); without one, the command that opens its pages here (« Commande ») and the answer. Requests are held back like
proposals, and no more than a hundred wait at once (`ASKS_MAX`).

A university is opened by who keeps the server, with an update, never from the site: on the server,

```
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --new-uni "Nanterre" "Bât. A" "Pelouse"
```

(its name, then the places of its calendar; the site keeps running). Its first admins, coms and
constituants are then typed in on the owner link, as for the first university.

## Search engines

Search engines may list the site: the wall, the lists, each text, each PDF and the calendar. Each address is sent with
its own title and description (for a text: its title and first words).

What is written on the wall can therefore be found by a search, such as the names in a compte rendu. The classes
cannot: `/robots.txt` keeps search engines out of the calendar's data (`/api/u/…/state`), and a class's contact is
only ever sent to admins.

They are asked to leave out what leads nowhere (an unknown university, a text that is deleted), the QR poster,
and the page of something that is only a link (the wall sends people straight to that link).
A deleted text leaves their results the next time they pass.

The pages are drawn in the browser. Google reads such pages; an engine that does not run the page's script
only sees the title and the description. Once the site is online, giving its address to Google Search Console
makes the first visit come sooner.

## What it does not do

- No notification, no feed: people see a new post when they come back.
- No images, and no other files than PDFs on the wall.
- The search does not read inside the PDFs: a compte rendu typed on the site is found by its words, a PDF only by
  its title.

## Put it online (OVH VPS, or any Debian/Ubuntu server with root access)

Shared web hosting cannot run this: it needs a machine where a program stays running.

1. Point your domain (an A record) to the server's address.
2. Copy this folder to the server and run the installer with your domain:

```bash
scp -r univpop root@YOUR-SERVER:/root/
```

```bash
ssh root@YOUR-SERVER "bash /root/univpop/deploy/install.sh univpop.example.org"
```

It installs Python, nginx and certbot, starts the site as a service, puts the shield against floods in place
(see *When things go wrong*), loads `classes-jussieu.json` if the database is new, and prints your **owner link** once.

3. Turn on HTTPS (on the server; it asks for an email and Let's Encrypt's terms):

```bash
certbot --nginx --redirect -d univpop.example.org
```

To update later, copy the folder again and rerun the installer: the database is kept.
`/var/lib/univpop/data.sqlite` and the PDFs in `/var/lib/univpop/data.files/` are the whole site; copies are saved
every 6 hours in `/var/lib/univpop/backups/` (the PDFs once each, in its folder `pdf`). Copy that folder off the
server now and then: if the server itself is lost, so are they.
If the server already runs Apache, the installer stops without changing anything.

### A server that already runs the calendar alone

Same thing: copy the folder again and rerun the installer. The classes, the history, the admin links and the
owner link stay as they are: the admins stay admins, and keep the calendar. The wall starts empty and waits for its
first com, named with the owner link.
`/jussieu` now opens the wall; the calendar is at `/jussieu/calendrier`.

This update has not been run on a real server yet: read the installer's output the first time.

## Coming from a Linktree

Once the site is online and you have a com's link, one command copies a Linktree page to the wall
(here `linktr.ee/jussieu.deter`), from this folder, on any computer with Python:

```bash
python3 import_linktree.py jussieu.deter 'https://univpop.example.org/jussieu#com=…'
```

- Each PDF is downloaded and kept by the site. It becomes a compte rendu (an article when neither its name nor
  its group says AG or compte rendu), dated from its name (`AG du 13/11/2026`), in a rubrique named after its
  Linktree group.
- Every other link becomes a link, with importance 4; the PDFs get 2. Change them afterwards as you like.
- The Linktree's link to the site itself is left out. Run again, it adds nothing twice.

Close the Linktree only after checking the wall: until this has run, the PDFs exist nowhere else.

## The old Nextcloud planning

It is no longer copied to the calendar: the script and its timer are gone. On a server
installed before, running `deploy/install.sh` again stops the timer and removes them.

## Add many classes at once

```bash
python3 server.py --db data.sqlite --import jussieu classes.json
```

`classes.json` is a list of `{"title", "date" (2026-11-13), "start" (14:00), "end", "place", "room", "host", "contact", "notes", "type", "inout", "gear"}`
(the last three are optional).
One invalid class and nothing is added.

## Tests

```bash
python3 -m unittest -v
```
