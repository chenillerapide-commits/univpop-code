# Guide: install Univpop

*Français : [guide.md](guide.md)*

<details>
<summary><b>I know what I am doing</b></summary>

| | |
|---|---|
| System | Ubuntu 24.04, 1 core, 1 GB |
| DNS | `A` → server IP |
| Code | `git clone https://github.com/chenillerapide-commits/univpop-code` |
| Install | `sudo bash univpop-code/deploy/install.sh ADDRESS "Name" "Place" "Place"` |
| HTTPS | `sudo certbot --nginx --redirect -d ADDRESS` |
| Owner link | end of the install, once only |
| Update | `sudo bash ~/univpop-code/deploy/update.sh` |
| New owner link | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --reset-owner --init` |
| Rename | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --rename-uni saclay "New name"` |
| List another university | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --link "Name" https://…` |
| Remove it | `sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --unlink "Name"` |
| Program | `/opt/univpop` |
| Data | `/var/lib/univpop/data.sqlite`, `/var/lib/univpop/data.files/` |
| Backups | `/var/lib/univpop/backups/`, every 6 h |
| Service | `univpop` (systemd), `127.0.0.1:8000`, behind nginx |
| Log | `sudo journalctl -u univpop` |
| Ports | 80, 443 |
</details>

One hour, a few euros a month. No knowledge needed: copy each command, press Enter, wait for it to finish.

The ▸ lines are special cases: click one only if it concerns you.
The 🤖 lines hold a text to paste into an AI, which guides you when the guide is no longer enough.

## Before you start

You need three things:

1. **A server**: a "VPS" running **Ubuntu 24.04**, the smallest on offer, at any host.
   It gives you an **IP address** (like `203.0.113.7`), a **user** (often `ubuntu`) and a **password**.
2. **An address** for the site, pointing to that server.
3. **The names of the places** of your classes ("Amphi 111", "Courtyard"…). They can be changed later.

<details>
<summary>🤖 I do not know which server to rent, or how</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
I want to rent a server to install Univpop, the site of a université populaire. I have never rented a server.

The setting:
- Univpop is free software: https://github.com/chenillerapide-commits/univpop-code
- The guide I am following: https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.en.md
- It installs on an Ubuntu 24.04 server with: sudo bash univpop-code/deploy/install.sh MY.ADDRESS "Name" "Place"
- On the server: the code is in /opt/univpop, the data in /var/lib/univpop/data.sqlite, the service is called "univpop" (systemd), nginx is in front, HTTPS comes from certbot.

The goal: I have rented the smallest VPS running Ubuntu 24.04 (1 core, 1 or 2 GB of memory, a few euros a month), and written down its IP address, its user name and its password or key. When that is done, tell me to go back to step 1 of the guide.

How to help me:
- I am a beginner: one step at a time, with exactly what to click or type.
- After each step, wait until I tell you what I see. Ask me to paste what the screen shows.
- Never ask me for a password, or for a link containing "#owner=", "#admin=", "#com=" or "#const=". If I paste one by mistake, tell me to replace it.
- Stay with the guide's method: do not offer other software or another way to install.
- Before any command that deletes or replaces something, warn me and tell me how to keep a copy.

Start by asking me which country I am in, my budget, and whether I already have a host in mind.
```
</details>

<details>
<summary>I want an address in univpop.fr</summary>

Follow [join.md](join.md), then come back here.
</details>

<details>
<summary>I have my own domain name</summary>

At whoever sold it to you, open the "DNS zone" and add an entry:

- type: `A`
- name: empty, or a sub-domain
- target: the server's IP address

It takes from a few minutes to an hour.
</details>

<details>
<summary>🤖 I cannot find where to do this at my domain seller</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
I have a domain name and a server. I must point the name to the server with a DNS entry of type A, and I cannot find how.

The setting:
- Univpop is free software: https://github.com/chenillerapide-commits/univpop-code
- The guide I am following: https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.en.md
- It installs on an Ubuntu 24.04 server with: sudo bash univpop-code/deploy/install.sh MY.ADDRESS "Name" "Place"
- On the server: the code is in /opt/univpop, the data in /var/lib/univpop/data.sqlite, the service is called "univpop" (systemd), nginx is in front, HTTPS comes from certbot.

The goal: the command "ping -c 1 MY.ADDRESS" shows my server's IP address. When that is done, tell me to go back to step 1 of the guide.

How to help me:
- I am a beginner: one step at a time, with exactly what to click or type.
- After each step, wait until I tell you what I see. Ask me to paste what the screen shows.
- Never ask me for a password, or for a link containing "#owner=", "#admin=", "#com=" or "#const=". If I paste one by mistake, tell me to replace it.
- Stay with the guide's method: do not offer other software or another way to install.
- Before any command that deletes or replaces something, warn me and tell me how to keep a copy.

Start by asking me where I bought the domain name, and the exact address I want for the site.
```
</details>

In the commands below, replace `ubuntu`, `203.0.113.7`, `saclay.univpop.fr`, `Saclay` and the places with yours.

## 1. Connect to the server

Open a terminal: **Terminal** on Mac and Linux, **PowerShell** on Windows.

```bash
ssh ubuntu@203.0.113.7
```

- To the question `Are you sure you want to continue connecting`, answer `yes`.
- Type the password. **Nothing shows while you type**; that is normal.

**You should see** a line ending in `$` or `#`: you are inside the server.

<details>
<summary>"Permission denied"</summary>

Wrong user or wrong password. Read the host's message again: the user may be `root` or `debian`.
</details>

<details>
<summary>The host gave me a key, not a password</summary>

Point to the key's file:

```bash
ssh -i path/to/the-key ubuntu@203.0.113.7
```
</details>

<details>
<summary>It asks me to change the password</summary>

Type the old one, then the new one twice. It disconnects you: connect again with the new one.
</details>

<details>
<summary>🤖 I still cannot connect</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
I must connect to my server with the ssh command, and it does not work.

The setting:
- Univpop is free software: https://github.com/chenillerapide-commits/univpop-code
- The guide I am following: https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.en.md
- It installs on an Ubuntu 24.04 server with: sudo bash univpop-code/deploy/install.sh MY.ADDRESS "Name" "Place"
- On the server: the code is in /opt/univpop, the data in /var/lib/univpop/data.sqlite, the service is called "univpop" (systemd), nginx is in front, HTTPS comes from certbot.

The goal: I see the server's prompt (a line ending in $ or #). When that is done, tell me to go back to step 2 of the guide.

How to help me:
- I am a beginner: one step at a time, with exactly what to click or type.
- After each step, wait until I tell you what I see. Ask me to paste what the screen shows.
- Never ask me for a password, or for a link containing "#owner=", "#admin=", "#com=" or "#const=". If I paste one by mistake, tell me to replace it.
- Stay with the guide's method: do not offer other software or another way to install.
- Before any command that deletes or replaces something, warn me and tell me how to keep a copy.

Start by asking me my computer (Mac, Windows, Linux), my host, the exact command I typed (without any password) and the exact message shown.
```
</details>

## 2. Install

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone https://github.com/chenillerapide-commits/univpop-code
```

Your address, the name of your university, then your places, each in quotes:

```bash
sudo bash univpop-code/deploy/install.sh saclay.univpop.fr "Saclay" "MaPS (bât. 399)" "Pelouse"
```

**You should see**, at the end:

```
The site answers on http://saclay.univpop.fr/
Your owner link, shown this one time only. Keep it secret:
    https://saclay.univpop.fr/#owner=…
```

**Copy that owner link to a safe place straight away.** It is the site's password: send it to nobody.

<details>
<summary>"sudo" asks for a password</summary>

It is the same one you connect with. It does not show either.
</details>

<details>
<summary>My user is "root"</summary>

The commands are the same. If the server answers `sudo: command not found`, run this first:

```bash
apt update && apt install -y sudo
```
</details>

<details>
<summary>"destination path 'univpop-code' already exists"</summary>

The code is already there. Go on to the next command.
</details>

<details>
<summary>"Nom invalide"</summary>

The university's name is refused. Choose another and run the same command again.
</details>

<details>
<summary>"Apache is already serving this machine"</summary>

This server already hosts something else. Rent a new server for Univpop.
</details>

<details>
<summary>"The service did not start"</summary>

This command shows why:

```bash
sudo journalctl -u univpop -n 30
```
</details>

<details>
<summary>🤖 The install stops on another error</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
I am connected to my server and the Univpop install command stops on an error.

The setting:
- Univpop is free software: https://github.com/chenillerapide-commits/univpop-code
- The guide I am following: https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.en.md
- It installs on an Ubuntu 24.04 server with: sudo bash univpop-code/deploy/install.sh MY.ADDRESS "Name" "Place"
- On the server: the code is in /opt/univpop, the data in /var/lib/univpop/data.sqlite, the service is called "univpop" (systemd), nginx is in front, HTTPS comes from certbot.

The goal: the install command ends with "The site answers on http://…" and prints the owner link. It can be run again as many times as needed: it never touches existing data. When that is done, tell me to go back to step 3 of the guide.

How to help me:
- I am a beginner: one step at a time, with exactly what to click or type.
- After each step, wait until I tell you what I see. Ask me to paste what the screen shows.
- Never ask me for a password, or for a link containing "#owner=", "#admin=", "#com=" or "#const=". If I paste one by mistake, tell me to replace it.
- Stay with the guide's method: do not offer other software or another way to install.
- Before any command that deletes or replaces something, warn me and tell me how to keep a copy.

Start by asking me to paste the last 30 lines shown, reminding me to remove any link containing "#owner=".
```
</details>

## 3. Turn on HTTPS

```bash
sudo certbot --nginx --redirect -d saclay.univpop.fr
```

It asks for an email address, then to accept the terms (`Y`), then whether to receive news (`N`).

**You should see** `Congratulations!`. Open `https://saclay.univpop.fr` in your browser: the site is there.

<details>
<summary>The command fails</summary>

The address does not point to the server yet. Check:

```bash
ping -c 1 saclay.univpop.fr
```

- If the IP address shown is not your server's: wait, then try again.
- If it is the right one: at your host, check that ports 80 and 443 are open.
</details>

<details>
<summary>🤖 It still fails</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
Univpop is installed on my server and answers on http, but the command "sudo certbot --nginx --redirect -d MY.ADDRESS" fails.

The setting:
- Univpop is free software: https://github.com/chenillerapide-commits/univpop-code
- The guide I am following: https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.en.md
- It installs on an Ubuntu 24.04 server with: sudo bash univpop-code/deploy/install.sh MY.ADDRESS "Name" "Place"
- On the server: the code is in /opt/univpop, the data in /var/lib/univpop/data.sqlite, the service is called "univpop" (systemd), nginx is in front, HTTPS comes from certbot.

The goal: https://MY.ADDRESS opens the site in my browser, with no warning. When that is done, tell me to go back to step 4 of the guide.

How to help me:
- I am a beginner: one step at a time, with exactly what to click or type.
- After each step, wait until I tell you what I see. Ask me to paste what the screen shows.
- Never ask me for a password, or for a link containing "#owner=", "#admin=", "#com=" or "#const=". If I paste one by mistake, tell me to replace it.
- Stay with the guide's method: do not offer other software or another way to install.
- Before any command that deletes or replaces something, warn me and tell me how to keep a copy.

Start by asking me my address, what "ping -c 1 MY.ADDRESS" shows, and certbot's exact message.
```
</details>

## 4. Name the first members

Open the owner link in your browser.

![The owner's screen](img/proprietaire.jpg)

Type a name, press « Inscrire »: a **personal link** is shown, once only. Hand it to that person.

- **Admins**: keep the calendar.
- **Coms**: keep the wall.
- **Constituants**: six, form the assembly.

After that the members choose each other: [how-it-works.md](how-it-works.md).

<details>
<summary>I lost the owner link</summary>

On the server:

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --reset-owner --init
```

A new link is printed. Replace `http://127.0.0.1:8000` with `https://` and your address. The old one stops working.
</details>

## Done

The site runs by itself, restarts by itself and backs itself up.

## Update

Connect (step 1), then:

```bash
sudo bash ~/univpop-code/deploy/update.sh
```

**You should see** `Updated: https://saclay.univpop.fr/`. The data is not touched.

## Back up

The server keeps a copy every six hours. Now and then, bring them home.

On the server:

```bash
sudo tar -C /var/lib/univpop -czf ~/backup.tar.gz backups
```

On your computer, in a new terminal:

```bash
scp ubuntu@203.0.113.7:backup.tar.gz .
```

Keep this file to yourself: it holds what people left for the admins.

<details>
<summary>Go back to a backup</summary>

On the server. Look at the copies, choose the last good one:

```bash
ls /var/lib/univpop/backups/
```

```bash
sudo systemctl stop univpop
```

With the name of the copy you chose:

```bash
sudo -u univpop cp /var/lib/univpop/backups/calendrier-YYYYMMDD-HHMMSS.sqlite /var/lib/univpop/data.sqlite
```

```bash
sudo -u univpop cp -r /var/lib/univpop/backups/pdf/. /var/lib/univpop/data.files/
```

```bash
sudo systemctl start univpop
```

Everything is again as it was when that copy was made, members' links and owner link included.
</details>

## When it breaks

Connect (step 1). Most of the time this is enough:

```bash
sudo systemctl restart univpop nginx
```

Otherwise, look at what the site says:

```bash
sudo journalctl -u univpop -n 30 --no-pager
```

<details>
<summary>"Your connection is not private" in the browser</summary>

The HTTPS certificate was not renewed. Run:

```bash
sudo certbot renew
```
</details>

<details>
<summary>The server restarted</summary>

Nothing to do: the site starts again by itself. Wait a minute.
</details>

<details>
<summary>A member's link leaked, or a member misbehaves</summary>

This is not a breakdown: the other members revoke them from the site, under « Membres ».
See [how-it-works.md](how-it-works.md).
</details>

<details>
<summary>🤖 Ask an AI to find what broke</summary>

Copy this whole block into a conversation with an AI (Claude, ChatGPT, Le Chat…). **Never paste a password or the owner link into it.**

```text
My Univpop site was working and no longer is.

The setting:
- Univpop is free software: https://github.com/chenillerapide-commits/univpop-code
- The guide I am following: https://github.com/chenillerapide-commits/univpop-code/blob/main/docs/guide.en.md
- It installs on an Ubuntu 24.04 server with: sudo bash univpop-code/deploy/install.sh MY.ADDRESS "Name" "Place"
- On the server: the code is in /opt/univpop, the data in /var/lib/univpop/data.sqlite, the service is called "univpop" (systemd), nginx is in front, HTTPS comes from certbot.

The goal: the site opens again on https, with none of the data lost. Never make me delete /var/lib/univpop. Before any repair, have me make a copy: sudo cp -a /var/lib/univpop /var/lib/univpop-copy. If nothing else works, guide me back to a backup, as the guide explains.

How to help me:
- I am a beginner: one step at a time, with exactly what to click or type.
- After each step, wait until I tell you what I see. Ask me to paste what the screen shows.
- Never ask me for a password, or for a link containing "#owner=", "#admin=", "#com=" or "#const=". If I paste one by mistake, tell me to replace it.
- Stay with the guide's method: do not offer other software or another way to install.
- Before any command that deletes or replaces something, warn me and tell me how to keep a copy.

Start by asking me what I see in the browser, then to paste what these three commands show: "sudo systemctl status univpop --no-pager", "sudo journalctl -u univpop -n 30 --no-pager", "sudo nginx -t".
```
</details>

## Changing something

<details>
<summary>The places and the rooms</summary>

No need for the server: an admin changes them from the site's calendar.
</details>

<details>
<summary>The university's name</summary>

With the word that follows the `/` in the site's address (`saclay`), then the new name:

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --rename-uni saclay "Paris-Saclay"
```

Only the name shown changes. The address and every link already given stay the same.
</details>

<details>
<summary>The site's address</summary>

Point the new address to the server, then run the install and HTTPS again with it:

```bash
sudo bash ~/univpop-code/deploy/install.sh new.address
```

```bash
sudo certbot --nginx --redirect -d new.address
```

The members' links keep their end: only the start of the address changes.
</details>

<details>
<summary>The server</summary>

On the old server:

```bash
sudo systemctl stop univpop
```

```bash
sudo tar -C /var/lib -czf ~/univpop.tar.gz univpop
```

On your computer, with the IP addresses of the old one, then the new one:

```bash
scp ubuntu@203.0.113.7:univpop.tar.gz .
```

```bash
scp univpop.tar.gz ubuntu@203.0.113.8:
```

On the new server, **before** installing:

```bash
sudo tar -C /var/lib -xzf ~/univpop.tar.gz
```

Then point the address to the new server and follow the guide from step 2. Everything is kept: texts, classes, members, owner link.
</details>

<details>
<summary>The owner</summary>

Give the new person access to the server at the host. They make themselves a new owner link
("I lost the owner link", step 4): yours stops working.
</details>

<details>
<summary>The code, because the constitution changed</summary>

See the end of [how-it-works.md](how-it-works.md).
</details>

<details>
<summary>Stopping the site</summary>

Bring a backup home, then delete the server at the host. If you had an address in univpop.fr, say so, so that it is withdrawn.
</details>

## List the other universities

The arrow beside the university's name opens the list of the others.

<details>
<summary>Add a university to that list, or remove one</summary>

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --link "Jussieu" https://univpop.fr/jussieu
```

```bash
sudo -u univpop python3 /opt/univpop/server.py --db /var/lib/univpop/data.sqlite --unlink "Jussieu"
```
</details>
