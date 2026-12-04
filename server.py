#!/usr/bin/env python3
"""Univpop : le site des universités populaires.

One file, Python 3.9+, standard library only. Data lives in one SQLite file;
the PDFs admins attach are kept in a folder beside it (data.sqlite: data.files).

    python3 server.py --port 8000 --db data.sqlite

Each university has its own page. It opens on a wall of what its admins post
(announcements, links, comptes rendus, articles); the calendar of its classes
is one section of it (/jussieu/calendrier).

The wall: everyone can read, only admins can change anything. Every change is
written in a journal; what is deleted waits 30 days in a trash.

The calendar: anyone proposes a change, and it takes effect with an admin's
agreement; any admin can undo it.

Each university is on its own (see CONSTITUTION.md): its coms keep its wall,
its admins its calendar, its assembly its constitution. A member is a personal
secret link, valid for one university. The first start prints the owner link
once. Keep it secret: it gives their links to the first members a general
assembly named, and applies what the assemblies voted.
"""
import argparse
import datetime
import hashlib
import ipaddress
import html
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:  # a day starts at midnight in Paris, wherever the server is
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:  # no time zones on this machine: its own clock
    PARIS = None


def local_now():
    return datetime.datetime.now(PARIS)

HERE = Path(__file__).resolve().parent
SLUG = r"[a-z0-9][a-z0-9-]{0,39}"
DAYS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
# ---- the calendar: what a class holds
# type ("Cours, Débat"), inout ("Intérieur, Extérieur") and gear ("Tableau, Feutres") are choices joined by commas
# tbc: "1" while its room is asked for and not obtained yet (« salle à confirmer »)
FIELDS = ("title", "date", "start", "end", "place", "room", "host", "contact", "notes", "type", "inout", "gear", "tbc")
KEEP_CONTACT = 30  # days after its class that the contact left with a change is kept
LIMITS = {"title": 240, "place": 90, "room": 60, "host": 60, "contact": 60, "notes": 600,
          "type": 60, "inout": 30, "gear": 120}
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
# ---- the wall: an item is a short message, a link, a compte rendu or an article
KINDS = ("annonce", "lien", "cr", "article")
NETS = ("", "insta")               # what a link points to: anything, or an Instagram page
LEVELS = range(6)                  # importance, chosen by the admin: 5 is shown nearest the top of the page
LEVEL = 2                          # when none was chosen
# source: who wrote or published it (for a link: a short note). net: links only.
# group: the heading it is listed under ("AG étudiantes"): comptes rendus and articles only.
# file: its PDF, as the fingerprint the upload answered (see App.upload): everything but links.
ITEM_FIELDS = ("title", "date", "url", "source", "body", "net", "group", "file")
ITEM_LIMITS = {"title": 140, "date": 10, "url": 500, "source": 80, "body": 50000, "net": 5, "group": 40, "file": 64}
FILE_MAX = 10 * 2 ** 20    # bytes: one PDF
FILES_MAX = 500 * 2 ** 20  # bytes: all the PDFs of one university
FILE_WAIT = 86400000       # ms: how long a PDF that was sent waits for what it belongs to to be saved
TRASH_DAYS = 30   # how long a deleted thing, and the version before a change, can be brought back
LOG_KEEP = 300    # lines of the journal kept per university
# ---- the working groups (groupes de travail). Called « teams » in here: « group » is already the heading of a compte rendu.
# seek: what it is looking for. docs: the address of its documents.
# contact: how to reach it, shown to everyone; whatever the group chose to write.
TEAM_FIELDS = ("title", "body", "contact", "seek", "docs", "state")
TEAM_LIMITS = {"title": 200, "body": 1500, "contact": 200, "seek": 300, "docs": 500, "state": 10}
TEAM_STATES = ("ouvert", "complet", "termine")
IDEAS_MAX, IDEAS_WAIT, IDEA_VOTES = 300, 40, 60  # ideas of one university, those that wait, and the votes one internet
#   address gives one idea in a day (a whole campus can share an address)
TEAMS_WAIT = 40   # groups waiting for an admin: no more are taken beyond
TEAMS_MAX = 300   # groups of one university, online or waiting
MAX_POST = 320000  # bytes: the longest text of the wall, even sent with every letter escaped (\u00e9: 6 bytes)
MAX_POST_SHORT = 20000  # everything else is short

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
-- unis.open: from before, no longer read: every change to the calendar waits for an admin
-- unis.law: its own constitution, once its assembly has changed it; empty: the text every university starts from
-- unis.rooms: the rooms people can pick, as a JSON list of "Place Room" ("Atrium 249"); admins keep it up to date
-- unis.paused: the rooms of that list that cannot be picked for now
-- unis.perms: the rooms of that list where permanences are held (tutors who are there for whoever comes by): the day
--   grid shows them apart, at the right, and the form offers them, and only them, to a class of the type « Permanence »
-- unis.contact: where to write to that university, for everyone to read (a mail, an @name or a link); its admins set it
CREATE TABLE IF NOT EXISTS unis(id TEXT PRIMARY KEY, name TEXT NOT NULL, places TEXT NOT NULL,
  open INTEGER NOT NULL DEFAULT 1, rooms TEXT NOT NULL DEFAULT '[]', paused TEXT NOT NULL DEFAULT '[]',
  law TEXT NOT NULL DEFAULT '', perms TEXT NOT NULL DEFAULT '[]', contact TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS proposals(
  uni TEXT NOT NULL, n INTEGER NOT NULL, kind TEXT NOT NULL, target INTEGER,
  data TEXT, was TEXT, name TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'p',
  ts INTEGER NOT NULL, dec_by INTEGER, dec_ts INTEGER, orig TEXT, PRIMARY KEY(uni, n));
-- items: what the wall shows. data: the ITEM_FIELDS and the level as JSON. ts: last saved. author: the admin who saved it last.
-- Numbers are never given twice, so a shared address (/jussieu/12) never shows another text later.
-- items.gone: when it was put in the trash (empty: it is online)
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, kind TEXT NOT NULL,
  data TEXT NOT NULL, ts INTEGER NOT NULL, author INTEGER, gone INTEGER);
-- the wall's journal. what: add | edit | del | restore | purge. was: the item's data just before a change, so it can be undone.
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, ts INTEGER NOT NULL,
  admin INTEGER NOT NULL, what TEXT NOT NULL, item INTEGER NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, was TEXT);
-- files: the PDFs of the wall. The file itself is on the disk, named by its hash (see App.upload); one row per university that has it.
CREATE TABLE IF NOT EXISTS files(uni TEXT NOT NULL, hash TEXT NOT NULL, size INTEGER NOT NULL, ts INTEGER NOT NULL,
  PRIMARY KEY(uni, hash));
-- proposals.status: p (waiting) | a (applied) | r (refused) | u (applied, then undone by an admin)
-- proposals.orig: what was proposed, when the admin who accepted it corrected it first (data: what went online)
-- admins.status: pending (vote open) | invited (vote won, number not used yet) | active | revoked | refused.
-- Only the token's hash is stored. code: the hash of the number that makes the link, until it is used or too old.
CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, label TEXT NOT NULL,
  token TEXT NOT NULL UNIQUE, status TEXT NOT NULL, ts INTEGER NOT NULL, code TEXT, code_until INTEGER,
  role TEXT NOT NULL DEFAULT 'admin', named INTEGER NOT NULL DEFAULT 0);
-- admins.role: admin (the calendar) | com (the wall). named: typed in by the owner.
-- motions.body: who votes on it, the admins or the coms.
-- motions.kind: add (target = the pending admin) | revoke (target = an active admin)
CREATE TABLE IF NOT EXISTS motions(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, kind TEXT NOT NULL,
  target INTEGER NOT NULL, author INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open', ts INTEGER NOT NULL,
  body TEXT NOT NULL DEFAULT 'admin');
CREATE TABLE IF NOT EXISTS votes(motion INTEGER NOT NULL, admin INTEGER NOT NULL, yes INTEGER NOT NULL,
  PRIMARY KEY(motion, admin));
-- The assembly (CONSTITUTION.md, article 3): one in each university, and nothing crosses from one to another.
-- consts: its members, kept like the admins.
CREATE TABLE IF NOT EXISTS consts(id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL, token TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL, ts INTEGER NOT NULL, code TEXT, code_until INTEGER, named INTEGER NOT NULL DEFAULT 0,
  uni TEXT NOT NULL DEFAULT '');
-- acts: what is voted about it. kind: add (target = the pending constituant) | revoke (target = one in place)
--   | text (a change to the constitution, written in text). author: the name of whoever asked.
-- acts.article: a text only, and one article at a time. Its number when it changes one, 0 when it adds one.
--   about: the title that article had on the day it was proposed.
-- acts.stage: add only. 0 while the assembly votes; 1 once it proposes the person, and the admins and the coms vote.
-- acts.status: open | passed | rejected, and for a text the owner then says applied, or refused and why.
CREATE TABLE IF NOT EXISTS acts(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, target INTEGER,
  text TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open',
  stage INTEGER NOT NULL DEFAULT 0, why TEXT NOT NULL DEFAULT '', ts INTEGER NOT NULL,
  article INTEGER, about TEXT NOT NULL DEFAULT '', uni TEXT NOT NULL DEFAULT '');
-- act_votes.body: const (voter = consts.id) | admin | com (voter = admins.id), all of the act's university
CREATE TABLE IF NOT EXISTS act_votes(act INTEGER NOT NULL, body TEXT NOT NULL, voter INTEGER NOT NULL, yes INTEGER NOT NULL,
  PRIMARY KEY(act, body, voter));
-- teams: the working groups of a university (/jussieu?groupes). Anyone proposes one; an admin accepts it, and it is online.
-- data: the TEAM_FIELDS as JSON. status: p (waiting for an admin) | a (online). ts: its last change.
-- key: the hash of its own link, given once to whoever proposed it: the holder changes the group, without asking anyone.
CREATE TABLE IF NOT EXISTS teams(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, data TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'p', key TEXT NOT NULL UNIQUE, ts INTEGER NOT NULL);
-- visits: how many browsers opened the pages of a university each day (n), and how many of them for the first time (fresh).
-- Numbers only: no address, no identifier. The browser itself remembers that it was counted today (see App.visit).
-- counts: how many people were at a class, as an admin counted them. A number, nothing about who.
CREATE TABLE IF NOT EXISTS counts(class INTEGER PRIMARY KEY, uni TEXT NOT NULL, n INTEGER NOT NULL,
  by INTEGER NOT NULL, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS visits(uni TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0,
  fresh INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(uni, day));
-- retours: the notepad of a university's admins and coms: what they think should change or be added on the site,
-- a line each. The owner strikes a line through once it is done (done: when), or erases it.
CREATE TABLE IF NOT EXISTS retours(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, ts INTEGER NOT NULL,
  author INTEGER NOT NULL, text TEXT NOT NULL, done INTEGER);
-- ideas: the box of ideas of a university (/jussieu?idees): a subject someone would like a class about, one line.
-- Anyone proposes one; an admin accepts it, and it is online. votes: how many said they would come. A number, nothing about who.
CREATE TABLE IF NOT EXISTS ideas(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, ts INTEGER NOT NULL,
  text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'p', votes INTEGER NOT NULL DEFAULT 0);
-- asks: another université populaire asks for its own pages (/?nouvelle). Read by the owner only, who erases them.
-- asks.ip: the address of the server it runs itself, when it has one; sub: the name it wants in front of the site's (saclay.univpop.fr)
CREATE TABLE IF NOT EXISTS asks(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, name TEXT NOT NULL,
  places TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  sub TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '');
"""
RETOURS_MAX = 200  # retours of one university waiting for the owner
ASKS_MAX = 100  # requests waiting for the owner: no more are taken beyond
VISITS_MAX = 2000  # visits counted from one internet address in a day (a whole campus can share one): the rest is not


class Err(Exception):
    def __init__(self, status, msg, **extra):
        super().__init__(msg)
        self.status, self.msg, self.extra = status, msg, extra


CODE_DIGITS, CODE_DAYS, CODE_TRIES = 12, 7, 10  # a newcomer's number: its length, how long it lasts, wrong tries per hour
# Two kinds of members (see CONSTITUTION.md). Admins keep the calendar, coms keep the wall; nobody is both.
# Each kind elects and revokes its own at the majority. Each can also remove someone of the other kind:
# a third of the admins for a com, two thirds of the coms for an admin.
ROLES = {"admin": "admins", "com": "coms"}
ACROSS = {"admin": (1, 3), "com": (2, 3)}  # who votes: the share of them that is needed
FLOOR = {"admin": 4, "com": 6}  # a kind never shrinks below this: at that number or under it, nobody of it is revoked
# The assembly of a university alone changes its constitution. Six constituants at least: under six it decides
# nothing, and at six nobody leaves it. Twelve at most. The owner types in the first six; a text changes
# with three quarters of them.
ASM_MIN = 6  # an assembly has no most: as many constituants as it elects
ASM_TEXT = 3000  # letters of a proposal: it fits in a short message even with every letter escaped
ASM = "assemblee"  # its page: /jussieu/assemblee; never the name of a university
BODIES = {"const": "constituant·es", "admin": "admins", "com": "coms"}


def needed(kind, body, role, n):
    """How many voices of the n members who vote."""
    if kind == "revoke" and body != role:
        a, b = ACROSS[body]
        return max(1, -(-n * a // b))
    return n // 2 + 1


def asm_bodies(kind, stage):
    """Who votes on that, now: the assembly on its texts and on whom it proposes; the admins and the coms, each
    kind on its own, on who comes in and who goes out."""
    return ("const",) if kind == "text" or kind == "add" and not stage else ("admin", "com")


def asm_needed(kind, body, n):
    """How many voices of the n who vote in that body; None when the assembly is too small to decide."""
    if body != "const":
        return n // 2 + 1
    if n < ASM_MIN:
        return None
    return -(-n * 3 // 4) if kind == "text" else n // 2 + 1


def law():
    """The constitution every university starts from, as it is written."""
    try:
        return (HERE / "CONSTITUTION.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def titles(t):
    """The titles of the articles of that constitution, in order (the first is article 1)."""
    return [re.sub(r"^\d+\.?\s*", "", m).strip() for m in re.findall(r"^##[ \t]+(.+)$", t, re.M)]


def amend(t, article, new):
    """That constitution with one article rewritten, or with one more at its end (article 0)."""
    new = re.sub(r"(?m)^#+[ \t]*", "", new).strip()  # an article holds no heading: the count of articles stays true
    parts = re.split(r"(?m)^(##[ \t]+.+)$", t)  # what comes before the articles, then a heading and a body for each
    if article:
        parts[2 * article] = f"\n\n{new}\n\n"
        return "".join(parts).rstrip() + "\n"
    return f"{t.rstrip()}\n\n## {len(parts) // 2 + 1}\n\n{new}\n"


def typed(body):
    """The number someone typed, without its spaces; nothing when it is not one."""
    code = re.sub(r"\s", "", body.get("code", "")) if isinstance(body.get("code"), str) else ""
    return code if re.fullmatch(r"\d{%d}" % CODE_DIGITS, code) else ""


def code_hash(uni, code):
    return sha(f"code:{uni}:{code}")


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def now():
    return int(time.time() * 1000)


def text(v, limit, what):
    if not isinstance(v, str):
        raise Err(400, f"Champ invalide : {what}")
    v = v.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(v) > limit:
        raise Err(400, f"Champ trop long : {what}")
    return v


def pkey(s):
    """One place or one room, however its apostrophe, its capitals or its spaces were typed."""
    return re.sub(r"\s+", " ", s).strip().replace("’", "'").casefold()


def reachable(v):
    """Is there a way to reach someone in this: a mail, a phone number, an @name, or an address (t.me/name)?
    Anywhere in the text: « signal : @moi » is one."""
    return bool(re.search(r"[^@\s]+@[^@\s]+\.[^@\s.]{2,}", v)
                or any(8 <= len(re.sub(r"\D", "", m)) <= 15 for m in re.findall(r"[+\d][\d .()/-]{6,}", v))
                or re.search(r"(^|\s)@[\w.-]{2,}", v)
                or re.search(r"[\w-]+(\.[\w-]+)+/\S+", v))


def clean(d):
    """Validate a class sent by anyone on the internet; return only known fields."""
    if not isinstance(d, dict):
        raise Err(400, "Données invalides")
    out = {k: text(d.get(k, ""), LIMITS.get(k, 10), k) for k in FIELDS}
    out["title"] = re.sub(r"\s+", " ", out["title"])  # one line, however long
    if not out["title"]:
        raise Err(400, "Il manque le nom du cours")
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", out["date"]):
            raise ValueError
        datetime.date.fromisoformat(out["date"])
    except ValueError:
        raise Err(400, "Date invalide")
    if not TIME.fullmatch(out["start"]):
        raise Err(400, "Heure de début invalide")
    if out["end"] and (not TIME.fullmatch(out["end"]) or out["end"] <= out["start"]):
        raise Err(400, "Heure de fin invalide")
    if out["tbc"] not in ("", "1"):
        raise Err(400, "Champ invalide : tbc")
    return out


def link(v, net=""):
    """An address typed by an admin, as a full http(s) address. "@compte" is enough for Instagram."""
    if not v:
        return ""
    if net == "insta" and re.fullmatch(r"@?[A-Za-z0-9._]{1,30}", v):
        v = "https://www.instagram.com/" + v.lstrip("@") + "/"
    elif not re.match(r"https?://", v, re.I):  # "instagram.com/x": the https:// was left out
        v = "https://" + v
    try:  # only web addresses: never javascript:, data:, or anything a browser would run instead of open
        p = urllib.parse.urlsplit(v)
        ok = p.scheme.lower() in ("http", "https") and "." in (p.hostname or "") and not p.username and not p.password
    except ValueError:
        ok = False
    if not ok or re.search(r"[\x00-\x20\x7f<>\"'\\^`{|}]", v) or len(v) > ITEM_LIMITS["url"]:
        raise Err(400, "Adresse du lien invalide")
    return v


def day(v):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError
        datetime.date.fromisoformat(v)
    except ValueError:
        raise Err(400, "Date invalide")


def clean_item(kind, d):
    """Validate what an admin sent; return only known fields."""
    if kind not in KINDS or not isinstance(d, dict):
        raise Err(400, "Données invalides")
    out = {k: text(d.get(k, ""), ITEM_LIMITS[k], k) for k in ITEM_FIELDS}
    out["level"] = d.get("level", LEVEL)
    if type(out["level"]) is not int or out["level"] not in LEVELS:
        raise Err(400, "Importance invalide")
    if not out["title"]:
        raise Err(400, "Il manque le titre")
    if kind == "lien":
        out["date"] = out["body"] = out["group"] = out["file"] = ""
        if out["net"] not in NETS:
            raise Err(400, "Type de lien invalide")
        if not out["url"]:
            raise Err(400, "Il manque l’adresse du lien")
    elif kind == "annonce":  # title: the message, in big. body: a few details. date: the last day it is shown, if any.
        out["net"] = out["source"] = out["group"] = ""
        if out["date"]:
            day(out["date"])
        if len(out["body"]) > 600:
            raise Err(400, "Champ trop long : body")
    else:
        out["net"] = ""
        day(out["date"])
        if not out["url"] and not out["body"] and not out["file"]:
            raise Err(400, "Il faut un texte, un lien ou un PDF")
    if out["file"] and not re.fullmatch(r"[0-9a-f]{64}", out["file"]):
        raise Err(400, "PDF invalide")
    out["url"] = link(out["url"], out["net"])
    return out


def clean_team(d):
    """Validate a working group sent by anyone on the internet; return only known fields."""
    if not isinstance(d, dict):
        raise Err(400, "Données invalides")
    out = {k: text(d.get(k, ""), TEAM_LIMITS[k], k) for k in TEAM_FIELDS}
    for k in ("title", "contact", "seek"):  # one line each, however long
        out[k] = re.sub(r"\s+", " ", out[k])
    out["body"] = re.sub(r"\n{3,}", "\n\n", out["body"])
    if not out["title"]:
        raise Err(400, "Il manque le nom du groupe")
    if not out["body"]:
        raise Err(400, "Il manque la description")
    if not out["contact"]:
        raise Err(400, "Il manque un contact")
    out["state"] = out["state"] or TEAM_STATES[0]
    if out["state"] not in TEAM_STATES:
        raise Err(400, "État invalide")
    out["docs"] = link(out["docs"])
    return out


def stored(blob):
    """An item as it was saved, with the fields that came later."""
    return {"level": LEVEL, "group": "", "file": "", **json.loads(blob)}


def excerpt(body):
    """The first words of a text, for the lists. Headings are left out: they do not read as a sentence."""
    return re.sub(r"\s+", " ", re.sub(r"(?m)^#{1,3}\s+.*$", "", body)).strip()[:240]


def fold(s):
    """How a search compares texts: lower case, without accents."""
    return re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFD", s.lower()))


def snippet(body, at, width=150):
    """The words of a text around one place in it."""
    a = max(0, at - 50)
    if a:
        a = body.find(" ", a, at) + 1 or a  # start on a whole word
    b = min(len(body), a + width)
    out = re.sub(r"\s+", " ", re.sub(r"(?m)^#{1,3}\s+", "", body[a:b])).strip()
    return ("… " if a else "") + out + (" …" if b < len(body) else "")


# ---- QR code, for the poster. Byte mode, error correction M, versions 1 to 10 (up to 213 bytes): plenty for an address.
# per version: error-correction bytes per block, and the data bytes of each block
QR_BLOCKS = {1: (10, [16]), 2: (16, [28]), 3: (26, [44]), 4: (18, [32] * 2), 5: (24, [43] * 2), 6: (16, [27] * 4),
             7: (18, [31] * 4), 8: (22, [38, 38, 39, 39]), 9: (22, [36, 36, 36, 37, 37]), 10: (26, [43] * 4 + [44])}
QR_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
            9: [6, 26, 46], 10: [6, 28, 50]}
QR_MASKS = [lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0, lambda r, c: (r + c) % 3 == 0,
            lambda r, c: (r // 2 + c // 3) % 2 == 0, lambda r, c: r * c % 2 + r * c % 3 == 0,
            lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0, lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0]
GF_EXP, GF_LOG = [0] * 510, [0] * 256  # the field the error correction is computed in
_x = 1
for _i in range(255):
    GF_EXP[_i] = GF_EXP[_i + 255] = _x
    GF_LOG[_x] = _i
    _x = _x << 1 ^ (0x11D if _x & 0x80 else 0)


def gf_mul(a, b):
    return GF_EXP[GF_LOG[a] + GF_LOG[b]] if a and b else 0


def qr_ec(data, n):
    """The n error-correction bytes of a block (Reed-Solomon)."""
    gen = [1]
    for i in range(n):
        gen = [a ^ gf_mul(b, GF_EXP[i]) for a, b in zip(gen + [0], [0] + gen)]
    rem = [0] * n
    for byte in data:
        lead = byte ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(n):
            rem[j] ^= gf_mul(gen[j + 1], lead)
    return rem


def qr_penalty(m):
    """How hard a grid is to scan, by the standard's four rules; the mask with the lowest score is used."""
    n, score = len(m), 0
    lines = ["".join(map(str, row)) for row in m] + ["".join(str(m[r][c]) for r in range(n)) for c in range(n)]
    for line in lines:
        score += sum(len(run) - 2 for run in re.findall(r"0{5,}|1{5,}", line))  # long runs of one colour
        score += 40 * (len(re.findall(r"(?=10111010000)", line)) + len(re.findall(r"(?=00001011101)", line)))  # fake finders
    score += 3 * sum(m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    dark = sum(map(sum, m))
    return score + 10 * (abs(dark * 20 - n * n * 10) // (n * n))  # far from half dark, half light


def qr(text, mask=None):
    """The QR code of a text, as rows of 0 and 1 (1: dark). Without a mask number, the easiest one to scan is chosen."""
    raw = text.encode()
    for v in range(1, 11):
        ec, blocks = QR_BLOCKS[v]
        count = 8 if v < 10 else 16  # bits used to write the length
        if 4 + count + 8 * len(raw) <= 8 * sum(blocks):
            break
    else:
        raise Err(400, "Texte trop long pour un QR code")
    cap = sum(blocks)
    bits = "0100" + format(len(raw), f"0{count}b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, 8 * cap - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += ([0xEC, 0x11] * cap)[:cap - len(data)]
    parts, at = [], 0
    for size in blocks:
        parts.append(data[at:at + size])
        at += size
    ecs = [qr_ec(p, ec) for p in parts]
    # the blocks are woven together, so that a stain on the paper damages each of them a little
    woven = [p[i] for i in range(max(blocks)) for p in parts if i < len(p)] + [e[i] for i in range(ec) for e in ecs]
    stream = "".join(format(b, "08b") for b in woven)

    n = 17 + 4 * v
    m = [[None] * n for _ in range(n)]  # None: free for the data
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):  # the three big squares, and the light border around each
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                if 0 <= r0 + dr < n and 0 <= c0 + dc < n:
                    inside = 0 <= dr <= 6 and 0 <= dc <= 6
                    m[r0 + dr][c0 + dc] = int(inside and (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)))
    for i in range(8, n - 8):  # the dotted lines between them
        m[6][i] = m[i][6] = int(i % 2 == 0)
    last = QR_ALIGN[v][-1] if QR_ALIGN[v] else 0
    for r0 in QR_ALIGN[v]:  # the small squares
        for c0 in QR_ALIGN[v]:
            if (r0, c0) not in ((6, 6), (6, last), (last, 6)):
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        m[r0 + dr][c0 + dc] = int(max(abs(dr), abs(dc)) != 1)
    for i in range(9):  # room for the format bits, written once the mask is chosen
        for r, c in ((8, i), (i, 8), (8, n - 1 - i), (n - 1 - i, 8)):
            if (i < 8 or c == r == 8) and m[r][c] is None:
                m[r][c] = 0
    m[n - 8][8] = 1
    if v >= 7:  # the version number, written twice
        rem = v
        for _ in range(12):
            rem = rem << 1 ^ (rem >> 11) * 0x1F25
        for i in range(18):
            bit = (v << 12 | rem) >> i & 1
            m[i // 3][n - 11 + i % 3] = m[n - 11 + i % 3][i // 3] = bit
    cells, c, up = [], n - 1, True  # the path of the data: two columns at a time, up then down, from the right
    while c > 0:
        if c == 6:
            c -= 1
        for r in (range(n - 1, -1, -1) if up else range(n)):
            cells += [(r, cc) for cc in (c, c - 1) if m[r][cc] is None]
        up, c = not up, c - 2

    def masked(k):
        g = [row[:] for row in m]
        for i, (r, cc) in enumerate(cells):
            g[r][cc] = (i < len(stream) and stream[i] == "1") ^ QR_MASKS[k](r, cc)
        rem = k  # the format: error-correction level M (00) and the mask, protected and written twice
        for _ in range(10):
            rem = rem << 1 ^ (rem >> 9) * 0x537
        fmt = (k << 10 | rem) ^ 0x5412
        for i in range(15):
            bit = fmt >> i & 1
            r, cc = (i, 8) if i < 6 else (7, 8) if i == 6 else (8, 8) if i == 7 else (8, 7) if i == 8 else (8, 14 - i)
            g[r][cc] = bit
            r, cc = (8, n - 1 - i) if i < 8 else (n - 15 + i, 8)
            g[r][cc] = bit
        return [[int(x) for x in row] for row in g]

    return min((masked(k) for k in (range(8) if mask is None else [mask])), key=qr_penalty)


def outside(url):
    """The address of another server: https, a name, no path beyond the university's own (https://saclay.univpop.fr)."""
    url = str(url or "").strip().rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9]([a-z0-9.-]{0,120}[a-z0-9])?(/[a-z0-9-]{1,40})?", url):
        raise Err(400, "Adresse invalide : https://nom.exemple.fr")
    return url


def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40]


class App:
    """All the rules. Every public method runs inside one transaction (see tx)."""

    def __init__(self, db_path, rate_max=2, rate_window=60, rate_gap=0, reset_owner=False, first=None):
        # first: the name and the places of the university a new database starts with (Jussieu when none is given)
        named = first
        # anti-spam: at most rate_max changes per rate_window seconds from one internet address (admins exempt)
        self.db_path = str(db_path)
        self.files = Path(self.db_path).with_suffix(".files")  # the PDFs: data.sqlite → data.files/
        self.dead = set()  # PDFs dropped by the transaction in progress
        self.lock = threading.Lock()
        self.rate_max, self.rate_window, self.rate_gap = rate_max, rate_window, rate_gap
        self.hits = {}
        self.misses = {}  # wrong numbers typed, per internet address
        self.forgot = 0  # when the old contacts were last erased
        self.voted = {}  # votes for the ideas today per internet address, counted like the visits
        self.pings = {}  # visits counted today per internet address: in memory only, emptied each day
        self.new_owner_key = None
        self.first_made = None  # the university this start opened, when the database was new and one was named

        def init(c):
            c.executescript(SCHEMA)
            c.execute("BEGIN IMMEDIATE")
            cols = [r["name"] for r in c.execute("PRAGMA table_info(unis)")]  # database from before
            if "open" not in cols:
                c.execute("ALTER TABLE unis ADD COLUMN open INTEGER NOT NULL DEFAULT 1")
            if "rooms" not in cols:
                c.execute("ALTER TABLE unis ADD COLUMN rooms TEXT NOT NULL DEFAULT '[]'")
            if "paused" not in cols:
                c.execute("ALTER TABLE unis ADD COLUMN paused TEXT NOT NULL DEFAULT '[]'")
            if "law" not in cols:
                c.execute("ALTER TABLE unis ADD COLUMN law TEXT NOT NULL DEFAULT ''")
            if "perms" not in cols:
                c.execute("ALTER TABLE unis ADD COLUMN perms TEXT NOT NULL DEFAULT '[]'")
            if "contact" not in cols:  # the one address the pages showed until then was Jussieu's
                c.execute("ALTER TABLE unis ADD COLUMN contact TEXT NOT NULL DEFAULT ''")
                c.execute("UPDATE unis SET contact='communedejussieu@gmail.com' WHERE id='jussieu'")
            if "ip" not in [r["name"] for r in c.execute("PRAGMA table_info(asks)")]:
                c.execute("ALTER TABLE asks ADD COLUMN sub TEXT NOT NULL DEFAULT ''")
                c.execute("ALTER TABLE asks ADD COLUMN ip TEXT NOT NULL DEFAULT ''")
            if "orig" not in [r["name"] for r in c.execute("PRAGMA table_info(proposals)")]:
                c.execute("ALTER TABLE proposals ADD COLUMN orig TEXT")
            cols = [r["name"] for r in c.execute("PRAGMA table_info(admins)")]
            if "code" not in cols:
                c.execute("ALTER TABLE admins ADD COLUMN code TEXT")
                c.execute("ALTER TABLE admins ADD COLUMN code_until INTEGER")
            if "role" not in cols:  # before the coms: everyone was an admin, and stays one
                c.execute("ALTER TABLE admins ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'")
                c.execute("ALTER TABLE admins ADD COLUMN named INTEGER NOT NULL DEFAULT 0")
            if "article" not in [r["name"] for r in c.execute("PRAGMA table_info(acts)")]:
                c.execute("ALTER TABLE acts ADD COLUMN article INTEGER")
                c.execute("ALTER TABLE acts ADD COLUMN about TEXT NOT NULL DEFAULT ''")
            if "uni" not in [r["name"] for r in c.execute("PRAGMA table_info(consts)")]:
                # from before, when there was one assembly for the whole site: it becomes that of the first university
                first = c.execute("SELECT id FROM unis ORDER BY rowid LIMIT 1").fetchone()
                for t in ("consts", "acts"):
                    c.execute(f"ALTER TABLE {t} ADD COLUMN uni TEXT NOT NULL DEFAULT ''")
                    c.execute(f"UPDATE {t} SET uni=?", (first["id"] if first else "",))
            if "body" not in [r["name"] for r in c.execute("PRAGMA table_info(motions)")]:
                c.execute("ALTER TABLE motions ADD COLUMN body TEXT NOT NULL DEFAULT 'admin'")
            for r in c.execute("SELECT id,data FROM classes").fetchall():  # classes from before the newer fields
                d = json.loads(r["data"])
                if any(k not in d for k in FIELDS):
                    c.execute("UPDATE classes SET data=? WHERE id=?", (json.dumps(
                        {k: d.get(k, "") for k in FIELDS}, ensure_ascii=False, sort_keys=True), r["id"]))
            if reset_owner or not c.execute("SELECT 1 FROM meta WHERE k='owner'").fetchone():
                self.new_owner_key = secrets.token_urlsafe(24)
                c.execute("INSERT OR REPLACE INTO meta VALUES('owner', ?)", (sha(self.new_owner_key),))
            # contacts are erased for the changes made from now on: what was written before stays as it is
            c.execute("INSERT OR IGNORE INTO meta VALUES('contacts', ?)", (str(now()),))
            if not c.execute("SELECT 1 FROM unis").fetchone() and named:
                self.first_made = self.new_uni(c, named[0], list(named[1:]))["id"]
            elif not c.execute("SELECT 1 FROM unis").fetchone():
                c.execute("INSERT INTO unis(id,name,places) VALUES(?,?,?)", ("jussieu", "Jussieu", json.dumps(
                    ["Atrium", "Amphi", "À travers les barreaux"], ensure_ascii=False)))

        self.tx(init, begin=False)
        self.away = self.tx(lambda c: self.stored(c, "moved"))  # read once: a move is followed by a restart

    def tx(self, fn, begin=True):
        with self.lock:
            c = sqlite3.connect(self.db_path, isolation_level=None)
            c.row_factory = sqlite3.Row
            try:
                if begin:
                    c.execute("BEGIN IMMEDIATE")
                out = fn(c)
                if c.in_transaction:
                    c.execute("COMMIT")
                for h in self.dead:  # now that it is certain: off the disk, unless another university has the same PDF
                    if not c.execute("SELECT 1 FROM files WHERE hash=?", (h,)).fetchone():
                        try:
                            self.pdf_path(h).unlink(missing_ok=True)
                        except OSError:
                            pass
                return out
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise
            finally:
                self.dead = set()
                c.close()

    def pdf_path(self, h):
        return self.files / f"{h}.pdf"

    # ---- lookups
    def uni(self, c, uni):
        u = c.execute("SELECT * FROM unis WHERE id=?", (uni,)).fetchone()
        if not u:
            raise Err(404, "Université inconnue")
        return u

    def member(self, c, uni, token, role=None):
        """Whoever holds this link, admin or com (or only of that kind)."""
        if not token:
            return None
        m = c.execute("SELECT * FROM admins WHERE token=? AND uni=? AND status='active'",
                      (sha(token), uni)).fetchone()
        return m if m and role in (None, m["role"]) else None

    def admin(self, c, uni, token):
        return self.member(c, uni, token, "admin")

    def need_admin(self, c, uni, token):
        self.uni(c, uni)
        a = self.admin(c, uni, token)
        if not a:
            raise Err(403, "Réservé aux admins")
        return a

    def need_com(self, c, uni, token):
        self.uni(c, uni)
        a = self.member(c, uni, token, "com")
        if not a:
            raise Err(403, "Réservé aux coms")
        return a

    def need_member(self, c, uni, token):
        self.uni(c, uni)
        a = self.member(c, uni, token)
        if not a:
            raise Err(403, "Réservé aux admins et aux coms")
        return a

    def need_owner(self, c, token):
        row = c.execute("SELECT v FROM meta WHERE k='owner'").fetchone()
        if not token or not row or not secrets.compare_digest(row["v"], sha(token)):
            raise Err(403, "Lien propriétaire invalide")

    def active(self, c, uni, role="admin"):
        return c.execute("SELECT COUNT(*) FROM admins WHERE uni=? AND status='active' AND role=?",
                         (uni, role)).fetchone()[0]

    def taken(self, c, uni, label, role):
        """Nobody is admin and com at once: the name is refused when the other kind already has it."""
        other = "com" if role == "admin" else "admin"
        if any(r["label"].casefold() == label.casefold() for r in c.execute(
                "SELECT label FROM admins WHERE uni=? AND role=? AND status IN('active','pending','invited')", (uni, other))):
            raise Err(409, f"{label} est déjà {other} : personne n’est les deux")

    def tally(self, c, motion):
        """Votes of the members who are in place right now, among those who vote on it."""
        yes = no = 0
        for r in c.execute("SELECT v.yes FROM votes v JOIN admins a ON a.id=v.admin JOIN motions m ON m.id=v.motion "
                           "WHERE v.motion=? AND a.status='active' AND a.role=m.body", (motion,)):
            yes, no = yes + (r["yes"] == 1), no + (r["yes"] == 0)
        return yes, no

    def people(self, c, uni, me):
        """What an admin or a com sees of the members and of the votes."""
        self.settle(c, uni)
        rows = {r["id"]: r for r in c.execute("SELECT id,label,role,code FROM admins WHERE uni=?", (uni,))}
        count = {role: self.active(c, uni, role) for role in ROLES}
        out = {"admin": {"id": me["id"], "label": me["label"], "role": me["role"]}, "motions": [],
               # rev: this member may ask for that one to go (never when their kind is at its smallest)
               "admins": [{"id": r["id"], "label": r["label"], "status": r["status"], "role": r["role"],
                           "rev": r["status"] != "active" or count[r["role"]] > FLOOR[r["role"]]}
                          for r in c.execute("SELECT id,label,status,role FROM admins WHERE uni=? "
                                             "AND status IN('active','pending','invited') ORDER BY id", (uni,))]}
        for r in c.execute("SELECT * FROM motions WHERE uni=? ORDER BY id DESC LIMIT 40", (uni,)):
            yes, no = self.tally(c, r["id"])
            mine = c.execute("SELECT yes FROM votes WHERE motion=? AND admin=?", (r["id"], me["id"])).fetchone()
            t, n = rows.get(r["target"]), count[r["body"]]
            out["motions"].append({
                "id": r["id"], "kind": r["kind"], "target": r["target"], "label": t["label"] if t else "",
                "role": t["role"] if t else "admin", "body": r["body"],  # who it is about, who votes
                "by": rows[r["author"]]["label"] if r["author"] in rows else "", "yes": yes, "no": no,
                "mine": None if mine is None else bool(mine["yes"]),
                "used": t["code"] is None if t else True,  # the number of a newcomer has made its link
                "status": r["status"], "active": n,
                "need": needed(r["kind"], r["body"], t["role"] if t else r["body"], n), "ts": r["ts"]})
        out["assembly"] = self.asm_people(c, uni, me)
        out["retours"] = [{"id": r["id"], "ts": r["ts"], "text": r["text"], "done": bool(r["done"]),
                           "by": rows[r["author"]]["label"] if r["author"] in rows else ""} for r in c.execute(
            "SELECT * FROM retours WHERE uni=? ORDER BY id", (uni,))]
        # the working groups that wait for an admin: theirs to accept, from /jussieu?groupes
        out["teams"] = c.execute("SELECT COUNT(*) FROM teams WHERE uni=? AND status='p'",
                                 (uni,)).fetchone()[0] if me["role"] == "admin" else 0
        out["ideas"] = c.execute("SELECT COUNT(*) FROM ideas WHERE uni=? AND status='p'",  # and the subjects, from ?idees
                                 (uni,)).fetchone()[0] if me["role"] == "admin" else 0
        return out

    # ---- the calendar: everyone
    def stored(self, c, k):
        r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else {}

    def here(self, c):
        """The universities this server holds, without those that moved to a server of their own."""
        moved = self.stored(c, "moved")
        return [{"id": r["id"], "name": r["name"]} for r in c.execute("SELECT id,name FROM unis ORDER BY name")
                if r["id"] not in moved]

    def unis(self, c):
        """Those of this server, and those that live elsewhere (url): moved from here, or linked (see --link)."""
        moved, names = self.stored(c, "moved"), {r["id"]: r["name"] for r in c.execute("SELECT id,name FROM unis")}
        out = self.here(c) + [{"id": "", "name": names[k], "url": v} for k, v in moved.items() if k in names]
        out += [{"id": "", "name": k, "url": v} for k, v in self.stored(c, "links").items()]
        return sorted(out, key=lambda u: fold(u["name"]))

    def rename(self, c, uni, name):
        """Its name as the pages show it. Its address (/saclay) stays: every link already given keeps working.
        Command line only (--rename-uni)."""
        self.uni(c, uni)
        name = text(name, 60, "nom")
        if not name:
            raise Err(400, "Nom invalide")
        c.execute("UPDATE unis SET name=? WHERE id=?", (name, uni))
        return name

    def link(self, c, name, url=None):
        """A university that lives on another server, listed with those of this one. Command line only (--link, --unlink)."""
        name, links = text(name, 60, "nom"), self.stored(c, "links")
        if url is None:
            if name not in links:
                raise Err(404, "Aucun lien de ce nom")
            del links[name]
        else:
            links[name] = outside(url)
            if not name or len(links) > 200:
                raise Err(400, "Lien invalide")
        c.execute("INSERT OR REPLACE INTO meta VALUES('links', ?)", (json.dumps(links, ensure_ascii=False),))
        return name

    def move(self, c, uni, url=None):
        """This university now lives at that address: its pages here send people there, and nothing of it is changed
        here any more. Its data stays in this database, untouched. Without an address: it is back. Command line only."""
        self.uni(c, uni)
        moved = self.stored(c, "moved")
        if url is None:
            moved.pop(uni, None)
        else:
            moved[uni] = outside(url)
        c.execute("INSERT OR REPLACE INTO meta VALUES('moved', ?)", (json.dumps(moved),))
        return uni

    # ---- figures: everyone
    def visit(self, c, uni, body, ip, day=None):
        """A browser says it opened the pages of a university for the first time today ("fresh": for the first time ever).
        It says nothing else, and nothing else is kept: one is added to the number of the day."""
        self.uni(c, uni)
        day = day or local_now().strftime("%Y-%m-%d")
        if self.pings.get("day") != day:
            self.pings = {"day": day}
        self.pings[ip] = self.pings.get(ip, 0) + 1
        if self.pings[ip] <= VISITS_MAX:  # beyond: someone is making the number up
            c.execute("INSERT INTO visits(uni,day,n,fresh) VALUES(?,?,1,?) "
                      "ON CONFLICT(uni,day) DO UPDATE SET n=n+1, fresh=fresh+excluded.fresh",
                      (uni, day, 1 if body.get("fresh") is True else 0))
        return {"ok": True}

    def past_visits(self, c, uni, pairs, today=None):
        """The visitors of days from before the count, read elsewhere (the web server's log), as "2026-11-13=1230".
        Command line only (see --visits). A day keeps the larger of the two numbers: nothing counted here is lowered."""
        self.uni(c, uni)
        today = today or local_now().strftime("%Y-%m-%d")
        rows = []
        for p in pairs:
            m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})=(\d{1,7})", p)
            try:
                datetime.date.fromisoformat(m.group(1))
            except (AttributeError, ValueError):
                raise Err(400, f"Illisible : {p} (attendu : 2026-11-13=1230)")
            if m.group(1) > today:
                raise Err(400, f"Ce jour n’est pas encore passé : {m.group(1)}")
            rows.append((uni, m.group(1), int(m.group(2))))
        if not rows:
            raise Err(400, "Il manque les jours (2026-11-13=1230)")
        c.executemany("INSERT INTO visits(uni,day,n,fresh) VALUES(?,?,?,0) "
                      "ON CONFLICT(uni,day) DO UPDATE SET n=MAX(n, excluded.n)", rows)
        return len(rows)

    def stats(self, c, uni, at=None):
        """The figures of a university, for its « Stats » tab. Counts only: no contact, nothing about who came or who
        proposed. The one name it gives is that of each admin in place, which everyone reads already (article 4),
        with how many changes they accepted, refused, took back or made themselves."""
        self.uni(c, uni)
        at = at or local_now()
        today, hm = at.strftime("%Y-%m-%d"), at.strftime("%H:%M")
        mins = lambda t: int(t[:2]) * 60 + int(t[3:])
        per, types, places = {}, {}, {}
        past = coming = minutes = 0
        for r in c.execute("SELECT data FROM classes WHERE uni=?", (uni,)):
            d = json.loads(r["data"])
            per[d["date"]] = per.get(d["date"], 0) + 1
            if (d["date"], d["start"]) <= (today, hm):  # it has begun: it happened
                past += 1
                if d.get("end"):
                    minutes += mins(d["end"]) - mins(d["start"])
            else:
                coming += 1
            for t in filter(None, (x.strip() for x in d.get("type", "").split(","))):
                types[t] = types.get(t, 0) + 1
            p = re.sub(r"\s+", " ", d.get("place", "")).strip()
            if p:  # one place, however it was typed; shown as it was typed first
                places.setdefault(p.replace("’", "'").casefold(), [p, 0])[1] += 1
        changes = {}
        for r in c.execute("SELECT ts FROM proposals WHERE uni=?", (uni,)):
            day = datetime.datetime.fromtimestamp(r["ts"] / 1000, PARIS).strftime("%Y-%m-%d")
            changes[day] = changes.get(day, 0) + 1
        kinds = {r["kind"]: r["n"] for r in c.execute(
            "SELECT kind, COUNT(*) n FROM items WHERE uni=? AND gone IS NULL GROUP BY kind", (uni,))}
        visits = [[r["day"], r["n"], r["fresh"]] for r in c.execute(
            "SELECT day,n,fresh FROM visits WHERE uni=? ORDER BY day", (uni,))]
        admins = [[r["label"], r["n"]] for r in c.execute(
            "SELECT a.label, COUNT(*) n FROM proposals p JOIN admins a ON a.id=p.dec_by "
            "WHERE p.uni=? AND a.uni=p.uni AND a.role='admin' AND a.status='active' "
            "GROUP BY a.id ORDER BY n DESC, a.label LIMIT 10", (uni,))]
        most = lambda rows: sorted(([k, n] for k, n in rows), key=lambda x: (-x[1], x[0]))
        return {"today": today,
                "classes": {"past": past, "coming": coming, "hours": round(minutes / 60),
                            "days": [list(x) for x in sorted(per.items())],
                            "types": most(types.items()), "places": most(places.values())},
                "changes": {"total": sum(changes.values()), "days": [list(x) for x in sorted(changes.items())]},
                "admins": admins,
                "wall": {k: kinds.get(k, 0) for k in KINDS},
                # sum: visits, one per browser per day. total: browsers seen for the first time, since the count began
                "visits": {"sum": sum(v[1] for v in visits), "total": sum(v[2] for v in visits), "days": visits}}

    def ask(self, c, body, ip):
        """Anyone asks the owner to open the pages of another université populaire, and says how to be reached.
        Nothing is created: the owner reads the request with the owner link, answers by their own means, and erases it.
        The university itself is opened by an update (--new-uni)."""
        if body.get("website"):  # honeypot, as for the proposals
            raise Err(400, "Demande refusée")
        d = {k: re.sub(r"[ \t]+", " ", text(body.get(k, ""), n, k)) for k, n in (("name", 60), ("places", 300), ("contact", 90), ("note", 600))}
        if not d["name"]:
            raise Err(400, "Il manque le nom de l’université")
        if not d["contact"]:
            raise Err(400, "Il manque un contact")
        ip = text(body.get("ip", ""), 45, "ip")
        if ip:  # its own server: an address of the internet, written as four numbers
            try:
                a = ipaddress.IPv4Address(ip)
            except ValueError:
                raise Err(400, "Adresse IP invalide : quatre nombres, comme 203.0.113.7")
            if not a.is_global:
                raise Err(400, "Cette adresse IP n’est pas joignable depuis internet")
            ip = str(a)
        sub = slugify(text(body.get("sub", ""), 60, "adresse")) or (slugify(d["name"]) if ip else "")
        if c.execute("SELECT 1 FROM asks WHERE name=? AND contact=?", (d["name"], d["contact"])).fetchone():
            return {"ok": True}  # sent twice: once is enough
        self.throttle(ip)
        if c.execute("SELECT COUNT(*) FROM asks").fetchone()[0] >= ASKS_MAX:
            raise Err(429, "Trop de demandes en attente, réessayez plus tard")
        c.execute("INSERT INTO asks(ts,name,places,contact,note,sub,ip) VALUES(?,?,?,?,?,?,?)",
                  (now(), d["name"], d["places"], d["contact"], d["note"], sub, ip))
        return {"ok": True}

    def retour(self, c, uni, body, token):
        """An admin or a com adds a line to the notepad of their university: what should change or be added on the
        site. Its members and the owner read it."""
        me = self.need_member(c, uni, token)
        t = text(body.get("text", ""), 1000, "texte")
        if not t:
            raise Err(400, "Il manque le texte")
        if c.execute("SELECT 1 FROM retours WHERE uni=? AND author=? AND text=?", (uni, me["id"], t)).fetchone():
            return {"ok": True}  # sent twice: once is enough
        if c.execute("SELECT COUNT(*) FROM retours WHERE uni=? AND done IS NULL", (uni,)).fetchone()[0] >= RETOURS_MAX:
            raise Err(429, "Trop de retours en attente")
        c.execute("INSERT INTO retours(uni,ts,author,text) VALUES(?,?,?,?)", (uni, now(), me["id"], t))
        return {"ok": True}

    def owner_retour(self, c, rid, body, token):
        """The owner strikes a line of a notepad through once it is done ({"op": "done"}; "undo" takes that back), or
        erases it ("erase")."""
        self.need_owner(c, token)
        op = body.get("op")
        if op not in ("done", "undo", "erase"):
            raise Err(400, "Action invalide")
        if not (c.execute("DELETE FROM retours WHERE id=?", (rid,)) if op == "erase" else c.execute(
                "UPDATE retours SET done=? WHERE id=?", (now() if op == "done" else None, rid))).rowcount:
            raise Err(404, "Cette ligne n’existe plus")
        return {"ok": True}

    def owner_link(self, c, body, token):
        """The owner lists a university that lives on another server, or takes it off the list."""
        self.need_owner(c, token)
        self.link(c, body.get("name", ""), None if body.get("op") == "remove" else body.get("url", ""))
        return {"ok": True}

    def owner_ask(self, c, aid, token):
        """The owner erases a request, and the contact that came with it."""
        self.need_owner(c, token)
        if not c.execute("DELETE FROM asks WHERE id=?", (aid,)).rowcount:
            raise Err(404, "Cette demande n’existe plus")
        return {"ok": True}

    def forget(self, c, today=None):
        """Who proposes a change leaves a way to be reached, for the admins. It is erased KEEP_CONTACT days after the class."""
        since = int(c.execute("SELECT v FROM meta WHERE k='contacts'").fetchone()["v"])
        limit = ((today or datetime.date.today()) - datetime.timedelta(days=KEEP_CONTACT)).isoformat()
        for r in c.execute("SELECT uni,n,data,was FROM proposals WHERE name<>'' AND ts>=?", (since,)).fetchall():
            if max(json.loads(d)["date"] for d in (r["data"], r["was"]) if d) < limit:
                c.execute("UPDATE proposals SET name='' WHERE uni=? AND n=?", (r["uni"], r["n"]))

    def state(self, c, uni, token):
        u, adm = self.uni(c, uni), self.admin(c, uni, token)
        if time.time() - self.forgot > 3600:
            self.forgot = time.time()
            self.forget(c)
        labels = {r["id"]: r["label"] for r in c.execute("SELECT id,label FROM admins WHERE uni=?", (uni,))}

        def shown(d):  # a class as this reader may see it: the contact is for admins only
            return d if adm or not d else dict(d, contact="")
        props = []
        for r in c.execute("SELECT * FROM proposals WHERE uni=? ORDER BY n", (uni,)):
            p = {"n": r["n"], "kind": r["kind"], "target": r["target"],
                 "data": shown(json.loads(r["data"])) if r["data"] else None,
                 "was": shown(json.loads(r["was"])) if r["was"] else None,
                 "status": r["status"], "ts": r["ts"], "decTs": r["dec_ts"],
                 "auto": r["status"] == "a" and r["dec_by"] is None,  # from before: applied at once, no admin involved
                 "edited": bool(r["orig"])}  # the admin who accepted it corrected it first
            if adm:  # the proposer's name and who decided are for admins only
                p["name"], p["decBy"] = r["name"], labels.get(r["dec_by"], "")
            props.append(p)
        out = {"uni": {"id": u["id"], "name": u["name"], "contact": u["contact"], "places": json.loads(u["places"]),
                       "rooms": json.loads(u["rooms"]), "paused": json.loads(u["paused"]),
                       "perms": json.loads(u["perms"])},
               "classes": [dict(shown(json.loads(r["data"])), id=r["id"])
                           for r in c.execute("SELECT id,data FROM classes WHERE uni=? ORDER BY id", (uni,))],
               "proposals": props, "admin": None,
               # how many people were at a class, where an admin wrote it: {class id: number}
               "counts": {str(r["class"]): r["n"] for r in c.execute(
                   "SELECT k.class, k.n FROM counts k JOIN classes c ON c.id=k.class WHERE k.uni=?", (uni,))},
               "com": bool(self.member(c, uni, token, "com"))}  # a com's link is a good link, with nothing to do here
        if adm:
            out.update(self.people(c, uni, adm))
        return out

    def throttle(self, ip):
        t = time.time()
        h = [x for x in self.hits.get(ip, []) if t - x < self.rate_window]
        wait = 0
        if h and t - h[-1] < self.rate_gap:
            wait = self.rate_gap - (t - h[-1])
        if len(h) >= self.rate_max:
            wait = max(wait, self.rate_window - (t - h[0]))
        if wait > 0:
            self.hits[ip] = h
            raise Err(429, "Trop de propositions d’un coup, attendez un peu", wait=int(wait) + 1)
        if len(self.hits) > 5000:
            self.hits = {k: v for k, v in self.hits.items() if v and t - v[-1] < self.rate_window}
        self.hits[ip] = h + [t]

    def apply(self, c, uni, kind, target, blob):
        """Make a change to the calendar; returns the class it touched."""
        if kind == "add":
            return c.execute("INSERT INTO classes(uni,data) VALUES(?,?)", (uni, blob)).lastrowid
        if not c.execute("SELECT 1 FROM classes WHERE id=? AND uni=?", (target, uni)).fetchone():
            raise Err(409, "Ce cours n’existe plus")
        if kind == "edit":
            c.execute("UPDATE classes SET data=? WHERE id=?", (blob, target))
        else:
            c.execute("DELETE FROM classes WHERE id=?", (target,))
        return target

    def propose(self, c, uni, body, token, ip):
        """Anyone proposes a change to the calendar; it takes effect with an admin's agreement (article 1).
        An admin's own change has that agreement already."""
        self.uni(c, uni)
        adm = self.admin(c, uni, token)
        if body.get("website"):  # honeypot: people never see this field, bots fill it
            raise Err(400, "Proposition refusée")
        kind = body.get("kind")
        if kind not in ("add", "edit", "del"):
            raise Err(400, "Proposition invalide")
        name = text(body.get("name", ""), 60, "contact")
        if not adm and not name:  # the admins must be able to ask
            raise Err(400, "Il manque un contact")
        if not adm and not reachable(name):
            raise Err(400, "Contact illisible : un mail, un numéro ou un @nom")
        target = was = data = None
        if kind != "add":
            target = body.get("target")
            row = c.execute("SELECT data FROM classes WHERE id=? AND uni=?",
                            (target if isinstance(target, int) else -1, uni)).fetchone()
            if not row:
                raise Err(404, "Ce cours n’existe plus")
            was = json.loads(row["data"])
        if kind != "del":
            data = clean(body.get("data"))
            if kind == "edit" and not adm and not data["contact"]:
                data["contact"] = was.get("contact", "")  # they could not see it: an empty contact is not a removal
            if kind == "edit" and data == was:
                raise Err(400, "Rien n’a changé")
        blob = json.dumps(data, ensure_ascii=False, sort_keys=True) if data else None
        dup = c.execute("SELECT n FROM proposals WHERE uni=? AND status='p' AND kind=? AND target IS ? AND data IS ?",
                        (uni, kind, target, blob)).fetchone()
        if dup:  # the same proposal is already waiting: give its number back
            return {"n": dup["n"], "fresh": False}
        if kind == "add" and c.execute("SELECT 1 FROM classes WHERE uni=? AND data=?", (uni, blob)).fetchone():
            raise Err(409, "Ce cours est déjà dans le calendrier")
        if not adm:
            self.throttle(ip)
        n = c.execute("SELECT COALESCE(MAX(n),0)+1 FROM proposals WHERE uni=?", (uni,)).fetchone()[0]
        t = now()
        if adm:  # it is in the calendar now, and stays in the history so that any admin can undo it
            target = self.apply(c, uni, kind, target, blob)
        c.execute("INSERT INTO proposals(uni,n,kind,target,data,was,name,status,ts,dec_by,dec_ts) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (uni, n, kind, target, blob, json.dumps(was, ensure_ascii=False, sort_keys=True) if was else None,
                   name, "a" if adm else "p", t, adm["id"] if adm else None, t if adm else None))
        return {"n": n, "fresh": True, "applied": bool(adm)}

    # ---- the working groups: everyone reads them, anyone proposes one, an admin accepts it, its own link changes it
    def team_out(self, r, **more):
        return dict({k: json.loads(r["data"]).get(k, "") for k in TEAM_FIELDS}, id=r["id"], ts=r["ts"], **more)

    def teams(self, c, uni, token):
        """The groups that are online. An admin also reads those that wait."""
        u, adm = self.uni(c, uni), self.admin(c, uni, token)
        rows = c.execute("SELECT * FROM teams WHERE uni=? ORDER BY id", (uni,)).fetchall()
        out = {"uni": {"id": u["id"], "name": u["name"]}, "admin": bool(adm),
               "teams": [self.team_out(r) for r in rows if r["status"] == "a"]}
        if adm:
            out["waiting"] = [self.team_out(r) for r in rows if r["status"] == "p"]
        return out

    def teams_mine(self, c, uni, body):
        """The groups whose links this browser holds, in the order asked: each as it is now, waiting or online,
        and nothing for a link that no longer opens anything."""
        self.uni(c, uni)
        keys = body.get("keys")
        if not isinstance(keys, list) or len(keys) > 30 or not all(isinstance(k, str) and len(k) < 80 for k in keys):
            raise Err(400, "Données invalides")
        out = []
        for k in keys:
            r = c.execute("SELECT * FROM teams WHERE uni=? AND key=?", (uni, sha(k))).fetchone()
            out.append(self.team_out(r, status=r["status"]) if r else None)
        return {"teams": out}

    def team(self, c, uni, tid, body, token):
        """A group, for whoever may change it: an admin, or the holder of its link. Second: the admin, if it is one."""
        self.uni(c, uni)
        r = c.execute("SELECT * FROM teams WHERE id=? AND uni=?", (tid, uni)).fetchone()
        if not r:
            raise Err(404, "Ce groupe n’existe plus")
        adm, key = self.admin(c, uni, token), body.get("key")
        if not adm and not (isinstance(key, str) and key and secrets.compare_digest(r["key"], sha(key))):
            raise Err(403, "Réservé au groupe et aux admins")
        return r, adm

    def team_save(self, c, uni, body, token, ip, tid=None):
        """Anyone proposes a group: it waits for an admin, and its link is given here, once (an admin's own is online
        at once). Then whoever holds that link changes it, and the change is online at once."""
        if tid is not None:
            r, _ = self.team(c, uni, tid, body, token)
            data = clean_team(body.get("data"))
            if json.loads(r["data"]) == data:
                raise Err(400, "Rien n’a changé")
            c.execute("UPDATE teams SET data=?, ts=? WHERE id=?",
                      (json.dumps(data, ensure_ascii=False, sort_keys=True), now(), tid))
            return {"id": tid}
        self.uni(c, uni)
        adm = self.admin(c, uni, token)
        if body.get("website"):  # honeypot, as for the proposals
            raise Err(400, "Proposition refusée")
        data = clean_team(body.get("data"))
        rows = c.execute("SELECT data,status FROM teams WHERE uni=?", (uni,)).fetchall()
        if any(fold(json.loads(r["data"])["title"]) == fold(data["title"]) for r in rows):
            raise Err(409, "Ce groupe existe déjà")
        if not adm:
            self.throttle(ip)
            if sum(r["status"] == "p" for r in rows) >= TEAMS_WAIT:
                raise Err(429, "Trop de groupes en attente, réessayez plus tard")
        if len(rows) >= TEAMS_MAX:
            raise Err(429, "Trop de groupes")
        key = secrets.token_urlsafe(24)
        tid = c.execute("INSERT INTO teams(uni,data,status,key,ts) VALUES(?,?,?,?,?)", (
            uni, json.dumps(data, ensure_ascii=False, sort_keys=True), "a" if adm else "p", sha(key), now())).lastrowid
        return {"id": tid, "key": key, "online": bool(adm)}

    def team_decide(self, c, uni, tid, body, token):
        """An admin accepts a group that waits, and it is online; or refuses it, and nothing is kept of it."""
        self.need_admin(c, uni, token)
        r = c.execute("SELECT status FROM teams WHERE id=? AND uni=?", (tid, uni)).fetchone()
        if not r:
            raise Err(404, "Ce groupe n’existe plus")
        if r["status"] != "p":
            raise Err(409, "Déjà accepté")
        if body.get("accept") is True:
            c.execute("UPDATE teams SET status='a', ts=? WHERE id=?", (now(), tid))
        elif body.get("accept") is False:
            c.execute("DELETE FROM teams WHERE id=?", (tid,))
        else:
            raise Err(400, "Décision invalide")
        return {"ok": True}

    def team_delete(self, c, uni, tid, body, token):
        """The group itself or an admin removes it, with what it wrote."""
        self.team(c, uni, tid, body, token)
        c.execute("DELETE FROM teams WHERE id=?", (tid,))
        return {"ok": True}

    def team_key(self, c, uni, tid, token):
        """The link of a group was lost: an admin makes another one, given here once. The old one opens nothing any more."""
        self.need_admin(c, uni, token)
        key = secrets.token_urlsafe(24)
        if not c.execute("UPDATE teams SET key=? WHERE id=? AND uni=?", (sha(key), tid, uni)).rowcount:
            raise Err(404, "Ce groupe n’existe plus")
        return {"key": key}

    # ---- the box of ideas: everyone
    def ideas(self, c, uni, token):
        """The subjects that are online, the most asked first. An admin also reads those that wait."""
        u, adm = self.uni(c, uni), self.admin(c, uni, token)
        rows = c.execute("SELECT * FROM ideas WHERE uni=? ORDER BY votes DESC, id DESC", (uni,)).fetchall()
        one = lambda r: {"id": r["id"], "text": r["text"], "votes": r["votes"], "ts": r["ts"]}
        out = {"ideas": [one(r) for r in rows if r["status"] == "a"]}
        if adm:
            out["waiting"] = [one(r) for r in rows if r["status"] == "p"]
        return out

    def idea_save(self, c, uni, body, token, ip):
        """Anyone proposes a subject, in one line: it waits for an admin (an admin's own is online at once)."""
        self.uni(c, uni)
        adm = self.admin(c, uni, token)
        if body.get("website"):  # honeypot, as for the proposals
            raise Err(400, "Proposition refusée")
        t = re.sub(r"\s+", " ", text(body.get("text", ""), 140, "sujet"))
        if len(t) < 3:
            raise Err(400, "Il manque le sujet")
        if reachable(t):  # a subject, not a way to reach someone: nothing of the kind goes online from here
            raise Err(400, "Pas de contact ici")
        rows = c.execute("SELECT text,status FROM ideas WHERE uni=?", (uni,)).fetchall()
        if any(fold(r["text"]) == fold(t) for r in rows):
            raise Err(409, "Ce sujet est déjà proposé")
        if not adm:
            self.throttle(ip)
            if sum(r["status"] == "p" for r in rows) >= IDEAS_WAIT:
                raise Err(429, "Trop de sujets en attente, réessayez plus tard")
        if len(rows) >= IDEAS_MAX:
            raise Err(429, "Trop de sujets")
        c.execute("INSERT INTO ideas(uni,ts,text,status) VALUES(?,?,?,?)", (uni, now(), t, "a" if adm else "p"))
        return {"online": bool(adm)}

    def idea_vote(self, c, uni, iid, ip, day=None):
        """Someone would come to a class about that subject: one is added to its number, and nothing else is kept.
        The browser remembers that it said so."""
        self.uni(c, uni)
        day = day or local_now().strftime("%Y-%m-%d")
        if self.voted.get("day") != day:
            self.voted = {"day": day}
        k = (ip, iid)
        if self.voted.get(k, 0) >= IDEA_VOTES:
            raise Err(429, "Trop de voix d’un coup")
        if not c.execute("UPDATE ideas SET votes=votes+1 WHERE id=? AND uni=? AND status='a'", (iid, uni)).rowcount:
            raise Err(404, "Ce sujet n’existe plus")
        self.voted[k] = self.voted.get(k, 0) + 1
        return {"ok": True}

    def idea_decide(self, c, uni, iid, body, token):
        """An admin accepts a subject that waits, and it is online ({"accept": true}); or erases one, waiting or
        online ({"accept": false}): a class about it was given, or it has no place here."""
        self.need_admin(c, uni, token)
        r = c.execute("SELECT status FROM ideas WHERE id=? AND uni=?", (iid, uni)).fetchone()
        if not r:
            raise Err(404, "Ce sujet n’existe plus")
        if body.get("accept") is True:
            if r["status"] != "p":
                raise Err(409, "Déjà accepté")
            c.execute("UPDATE ideas SET status='a', ts=? WHERE id=?", (now(), iid))
        elif body.get("accept") is False:
            c.execute("DELETE FROM ideas WHERE id=?", (iid,))
        else:
            raise Err(400, "Décision invalide")
        return {"ok": True}

    def set_contact(self, c, uni, body, token):
        """Where to write to the university, shown to everyone: a mail address, an @name or a link. Any admin, no vote.
        Empty: nothing is shown. Never a phone number: it would be someone's own."""
        self.need_admin(c, uni, token)
        t = re.sub(r"\s+", " ", text(body.get("contact", ""), 120, "contact"))
        if t and (any(len(re.sub(r"\D", "", m)) >= 8 for m in re.findall(r"[+\d][\d .()/-]{6,}", t)) or not reachable(t)):
            raise Err(400, "Contact illisible : un mail, un @nom ou un lien")
        c.execute("UPDATE unis SET contact=? WHERE id=?", (t, uni))
        return {"ok": True}

    # ---- the wall: everyone
    def wall(self, c, uni, token):
        """The whole wall of a university. The texts are left out: the page only shows their first words."""
        u, adm = self.uni(c, uni), self.member(c, uni, token)  # an admin reads the journal, and changes nothing
        items = []
        if adm:
            self.sweep(c, uni)
        for r in c.execute("SELECT id,kind,data,ts FROM items WHERE uni=? AND gone IS NULL ORDER BY id", (uni,)):
            d = stored(r["data"])
            body = d.pop("body")
            items.append(dict(d, id=r["id"], kind=r["kind"], ts=r["ts"], text=bool(body), excerpt=excerpt(body)))
        soon = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))  # a day of margin: the page knows its own today
        coming = sorted((dict(json.loads(r["data"]), id=r["id"]) for r in c.execute(
            "SELECT id,data FROM classes WHERE uni=?", (uni,))), key=lambda d: (d["date"], d["start"]))
        out = {"uni": {"id": u["id"], "name": u["name"], "contact": u["contact"]}, "items": items, "admin": None, "now": now(),
               # the next classes of the calendar, which the wall shows among its blocks: no contact, no notes
               "classes": [{k: d.get(k, "") for k in ("id", "title", "date", "start", "place", "room", "type", "tbc")}
                           for d in coming if d["date"] >= soon][:30]}
        if adm:
            labels = {r["id"]: r["label"] for r in c.execute("SELECT id,label FROM admins WHERE uni=?", (uni,))}
            out.update(self.people(c, uni, adm))
            out["trash"] = [{"id": r["id"], "kind": r["kind"], "title": json.loads(r["data"])["title"], "gone": r["gone"]}
                            for r in c.execute("SELECT * FROM items WHERE uni=? AND gone IS NOT NULL ORDER BY gone DESC, id DESC",
                                               (uni,))]
            out["log"] = [{"id": r["id"], "ts": r["ts"], "by": labels.get(r["admin"], ""), "what": r["what"],
                           "item": r["item"], "kind": r["kind"], "title": r["title"],
                           "undo": r["what"] == "edit" and r["was"] is not None}  # the version before is still kept
                          for r in c.execute("SELECT * FROM log WHERE uni=? ORDER BY id DESC LIMIT 60", (uni,))]
        return out

    def search(self, c, uni, query):
        """What holds every word of ?q=…, in its title, its source, its address, its group or its text
        (not in its PDF: those are not read).
        For each: the words of the text around the first one found there, or nothing."""
        self.uni(c, uni)
        q = text((query.get("q") or [""])[0], 80, "q")
        words = fold(q).split()
        hits = {}
        if words and max(map(len, words)) > 1:  # one letter alone finds everything
            for r in c.execute("SELECT id,data FROM items WHERE uni=? AND gone IS NULL ORDER BY id", (uni,)):
                d = stored(r["data"])
                body = unicodedata.normalize("NFC", d["body"])
                low, head = fold(body), fold(" ".join((d["title"], d["source"], d["url"], d["group"])))
                if all(w in head or w in low for w in words):
                    at = min((low.find(w) for w in words if w in low), default=-1)
                    # the place is counted in the text without accents: only used when it is the same place in the text itself
                    hits[r["id"]] = snippet(body, at) if at >= 0 and len(low) == len(body) else ""
        return {"q": q, "hits": hits}

    def item(self, c, uni, iid, token):
        """One announcement, link, compte rendu or article in full."""
        self.uni(c, uni)
        r = c.execute("SELECT * FROM items WHERE id=? AND uni=? AND gone IS NULL", (iid, uni)).fetchone()
        if not r:
            raise Err(404, "Cette page n’existe plus")
        out = dict(stored(r["data"]), id=r["id"], kind=r["kind"], ts=r["ts"])
        if self.member(c, uni, token):  # who saved it last is for admins and coms only
            a = c.execute("SELECT label FROM admins WHERE id=?", (r["author"],)).fetchone()
            out["by"] = a["label"] if a else ""
        return out

    def klass(self, c, uni, cid):
        r = c.execute("SELECT data FROM classes WHERE id=? AND uni=?", (cid, uni)).fetchone()
        return json.loads(r["data"]) if r else None

    def ics(self, c, uni, cid=None, today=None):
        """The classes of a university as a calendar file (iCalendar), for a phone's or a computer's calendar: one class
        (/jussieu/cours/12.ics), or all of them from a month ago on (/jussieu/calendrier.ics, which a calendar can follow).
        What everyone reads of a class, and nothing else: never its contact."""
        u = self.uni(c, uni)
        if cid is None:
            since = ((today or local_now().date()) - datetime.timedelta(days=30)).isoformat()
            rows = [(r["id"], json.loads(r["data"])) for r in c.execute("SELECT id,data FROM classes WHERE uni=? ORDER BY id", (uni,))]
            rows = [(i, d) for i, d in rows if d["date"] >= since]
        else:
            d = self.klass(c, uni, cid)
            if not d:
                raise Err(404, "Ce cours n’existe plus")
            rows = [(cid, d)]
        esc = lambda t: t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

        def utc(day, hm, plus=0):
            t = datetime.datetime.fromisoformat(f"{day}T{hm or '00:00'}").replace(tzinfo=PARIS) + datetime.timedelta(minutes=plus)
            return t.astimezone(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//univpop//FR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
               "X-WR-CALNAME:" + esc(f"Univpop {u['name']}"), "X-WR-TIMEZONE:Europe/Paris"]
        for i, d in rows:
            end = utc(d["date"], d["end"]) if d.get("end") and d["end"] > d["start"] else utc(d["date"], d["start"], 60)
            more = [x for x in (d.get("type", ""), d.get("host", ""), d.get("notes", "")) if x]
            out += ["BEGIN:VEVENT", f"UID:{uni}-{i}@univpop", "DTSTAMP:" + utc(d["date"], d["start"]),
                    "DTSTART:" + utc(d["date"], d["start"]), "DTEND:" + end,
                    "SUMMARY:" + esc(d["title"] + (" (à confirmer)" if d.get("tbc") else "")),
                    "LOCATION:" + esc(" ".join(x for x in (d.get("place", ""), d.get("room", "")) if x))]
            if more:
                out.append("DESCRIPTION:" + esc("\n".join(more)))
            out.append("END:VEVENT")
        out.append("END:VCALENDAR")
        lines = []
        for l in out:  # a line holds 75 bytes at most: the rest goes on the next ones, after a space
            b = l.encode()
            while len(b) > 75:
                k = 75
                while (b[k] & 0xC0) == 0x80:  # never in the middle of a letter
                    k -= 1
                lines.append(b[:k])
                b = b" " + b[k:]
            lines.append(b)
        return b"\r\n".join(lines) + b"\r\n"

    def head(self, c, uni, iid=0, cal=False, asm=False, cid=0):
        """Title and description of an address, for search engines and for the preview that chat apps show
        when it is shared. Third: whether the address leads somewhere (see page)."""
        what = "calendrier, comptes rendus, articles, réseaux"
        u = c.execute("SELECT name FROM unis WHERE id=?", (uni or "",)).fetchone()
        if not u:
            return "Univpop", f"Les universités populaires : {what}.", not uni  # the home, or an unknown university
        if asm:
            return (f"Assemblée constituante · {u['name']}",
                    f"{u['name']} : sa constitution, ses membres, et ce qui est proposé pour la changer.", True)
        if cid:  # one class (/jussieu/cours/12): what it is, when and where, for whoever is sent its address
            d = self.klass(c, uni, cid)
            if not d:
                return f"Calendrier · {u['name']}", f"{u['name']} : les cours, jour par jour.", False
            day = datetime.date.fromisoformat(d["date"])
            when = f"{DAYS_FR[day.weekday()]} {day.day}{'er' if day.day == 1 else ''} {MONTHS_FR[day.month - 1]}, {d['start'].replace(':', ' h ')}"
            where = " ".join(x for x in (d.get("place", ""), d.get("room", "")) if x)
            return (f"{d['title']} · {when}", " · ".join(x for x in (where, d.get("host", ""), f"Univpop {u['name']}") if x), True)
        if cal:
            return f"Calendrier · {u['name']}", f"{u['name']} : les cours, jour par jour.", True
        r = c.execute("SELECT data FROM items WHERE id=? AND uni=? AND gone IS NULL", (iid, uni)).fetchone() if iid else None
        if r:
            d = json.loads(r["data"])
            return (f"{d['title']} · Univpop {u['name']}",
                    excerpt(d["body"])[:200] or d["source"] or f"Univpop {u['name']}", bool(d["body"]))  # nothing to read: a title
        return f"Univpop · {u['name']}", f"{u['name']} : {what}.", not iid  # the wall, or a text that is gone

    def pdf(self, c, uni, iid):
        """The PDF of something that is online: its fingerprint, and the name to save it under."""
        r = c.execute("SELECT data FROM items WHERE id=? AND uni=? AND gone IS NULL", (iid, uni)).fetchone()
        d = stored(r["data"]) if r else {}
        if not d.get("file"):
            raise Err(404, "Page inconnue")
        return d["file"], d["title"]

    # ---- the wall: admins
    def upload(self, c, uni, data, token):
        """A PDF, sent before what it belongs to is saved. It is kept on the disk under its fingerprint
        (sha256): the answer is that fingerprint, which the item then holds as its "file"."""
        self.need_com(c, uni, token)
        if not isinstance(data, bytes) or not data.startswith(b"%PDF-"):
            raise Err(400, "Ce n’est pas un PDF")
        h = hashlib.sha256(data).hexdigest()
        if not c.execute("SELECT 1 FROM files WHERE uni=? AND hash=?", (uni, h)).fetchone():
            self.prune(c, uni)
            used = c.execute("SELECT COALESCE(SUM(size),0) FROM files WHERE uni=?", (uni,)).fetchone()[0]
            if used + len(data) > FILES_MAX:
                raise Err(413, "Plus de place pour les PDF")
            c.execute("INSERT INTO files(uni,hash,size,ts) VALUES(?,?,?,?)", (uni, h, len(data), now()))
        path = self.pdf_path(h)
        if not path.is_file():  # new, or lost from the disk
            self.files.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_bytes(data)
            part.replace(path)
        return {"file": h, "size": len(data)}

    def prune(self, c, uni, at_once=()):
        """Forget the PDFs that nothing holds any more: nothing online, nothing in the trash, no version
        kept for undoing. One that was just sent may belong to a form still open: it is given a day
        (at_once: those that must not wait)."""
        held = {stored(r[0])["file"] for r in c.execute(
            "SELECT data FROM items WHERE uni=? UNION ALL SELECT was FROM log WHERE uni=? AND was IS NOT NULL", (uni, uni))}
        old = now() - FILE_WAIT
        for r in c.execute("SELECT hash,ts FROM files WHERE uni=?", (uni,)).fetchall():
            if r["hash"] not in held and (r["ts"] < old or r["hash"] in at_once):
                c.execute("DELETE FROM files WHERE uni=? AND hash=?", (uni, r["hash"]))
                self.dead.add(r["hash"])  # off the disk once this is committed (see tx)

    def record(self, c, uni, adm, what, iid, kind, title, was=None):
        """One line of the journal: who did what to which item."""
        c.execute("INSERT INTO log(uni,ts,admin,what,item,kind,title,was) VALUES(?,?,?,?,?,?,?,?)",
                  (uni, now(), adm["id"], what, iid, kind, title, was))

    def sweep(self, c, uni):
        """After 30 days the trash is emptied and the versions kept for undoing are dropped; the journal keeps its last lines."""
        old = now() - TRASH_DAYS * 86400000
        n = c.execute("DELETE FROM items WHERE uni=? AND gone IS NOT NULL AND gone<?", (uni, old)).rowcount
        n += c.execute("UPDATE log SET was=NULL WHERE uni=? AND was IS NOT NULL AND ts<?", (uni, old)).rowcount
        if n:  # their PDFs go with them
            self.prune(c, uni)
        c.execute("DELETE FROM log WHERE uni=? AND id NOT IN (SELECT id FROM log WHERE uni=? ORDER BY id DESC LIMIT ?)",
                  (uni, uni, LOG_KEEP))

    def online(self, c, uni, iid):
        row = c.execute("SELECT kind,data,ts FROM items WHERE id=? AND uni=? AND gone IS NULL", (iid, uni)).fetchone()
        if not row:
            raise Err(404, "Cette page n’existe plus")
        return row

    def clean_item(self, c, uni, kind, d):
        data = clean_item(kind, d)
        if data["file"] and not c.execute("SELECT 1 FROM files WHERE uni=? AND hash=?", (uni, data["file"])).fetchone():
            raise Err(400, "Ce PDF n’est plus là : ajoutez-le de nouveau")  # sent more than a day ago, and never saved
        return data

    def save(self, c, uni, body, token, iid=None):
        """Add (no iid) or change an announcement, a link, a compte rendu or an article."""
        adm = self.need_com(c, uni, token)
        t = now()
        if iid is None:
            kind = body.get("kind")
            data = self.clean_item(c, uni, kind, body.get("data"))
            blob = json.dumps(data, ensure_ascii=False, sort_keys=True)
            if c.execute("SELECT 1 FROM items WHERE uni=? AND kind=? AND data=? AND gone IS NULL",
                         (uni, kind, blob)).fetchone():
                raise Err(409, "C’est déjà sur la page")
            iid = c.execute("INSERT INTO items(uni,kind,data,ts,author) VALUES(?,?,?,?,?)",
                            (uni, kind, blob, t, adm["id"])).lastrowid
            self.record(c, uni, adm, "add", iid, kind, data["title"])
            return {"id": iid, "ts": t}
        row = self.online(c, uni, iid)
        if body.get("ts") != row["ts"]:  # another admin saved it since this one opened the form
            raise Err(409, "Modifié entre-temps par quelqu’un d’autre")
        data = self.clean_item(c, uni, row["kind"], body.get("data"))
        blob = json.dumps(data, ensure_ascii=False, sort_keys=True)
        if data == stored(row["data"]):
            raise Err(400, "Rien n’a changé")
        t = max(t, row["ts"] + 1)
        c.execute("UPDATE items SET data=?, ts=?, author=? WHERE id=?", (blob, t, adm["id"], iid))
        self.record(c, uni, adm, "edit", iid, row["kind"], data["title"], was=row["data"])
        return {"id": iid, "ts": t}

    def delete(self, c, uni, iid, token):
        """Off the page and into the trash, where it waits 30 days."""
        adm = self.need_com(c, uni, token)
        row = self.online(c, uni, iid)
        c.execute("UPDATE items SET gone=? WHERE id=?", (now(), iid))
        self.record(c, uni, adm, "del", iid, row["kind"], json.loads(row["data"])["title"])
        self.sweep(c, uni)
        return {"id": iid}

    def trashed(self, c, uni, iid):
        row = c.execute("SELECT kind,data FROM items WHERE id=? AND uni=? AND gone IS NOT NULL", (iid, uni)).fetchone()
        if not row:
            raise Err(404, "Ce n’est plus dans la corbeille")
        return row

    def restore(self, c, uni, iid, token):
        """Out of the trash, back on the page as it was."""
        adm = self.need_com(c, uni, token)
        row = self.trashed(c, uni, iid)
        c.execute("UPDATE items SET gone=NULL WHERE id=?", (iid,))
        self.record(c, uni, adm, "restore", iid, row["kind"], json.loads(row["data"])["title"])
        return {"id": iid}

    def purge(self, c, uni, iid, token):
        """Gone for good, now: the item, its older versions, their PDFs, and its title in the journal."""
        adm = self.need_com(c, uni, token)
        row = self.trashed(c, uni, iid)
        pdfs = {stored(blob)["file"] for blob in [row["data"]] + [r["was"] for r in c.execute(
            "SELECT was FROM log WHERE uni=? AND item=? AND was IS NOT NULL", (uni, iid))]}
        c.execute("DELETE FROM items WHERE id=?", (iid,))
        c.execute("UPDATE log SET title='', was=NULL WHERE uni=? AND item=?", (uni, iid))
        self.prune(c, uni, at_once=pdfs)
        self.record(c, uni, adm, "purge", iid, row["kind"], "")
        return {"id": iid}

    def revert(self, c, uni, lid, token):
        """Undo a change from the journal: the item goes back to what it was just before that change."""
        adm = self.need_com(c, uni, token)
        entry = c.execute("SELECT item,was FROM log WHERE id=? AND uni=? AND what='edit' AND was IS NOT NULL",
                          (lid, uni)).fetchone()
        if not entry:
            raise Err(404, "Cette version n’est plus gardée")
        row = c.execute("SELECT kind,data,ts FROM items WHERE id=? AND uni=? AND gone IS NULL",
                        (entry["item"], uni)).fetchone()
        if not row:
            raise Err(409, "C’est dans la corbeille")
        if row["data"] == entry["was"]:
            raise Err(400, "Rien n’a changé")
        t = max(now(), row["ts"] + 1)
        c.execute("UPDATE items SET data=?, ts=?, author=? WHERE id=?", (entry["was"], t, adm["id"], entry["item"]))
        self.record(c, uni, adm, "edit", entry["item"], row["kind"], json.loads(entry["was"])["title"], was=row["data"])
        return {"id": entry["item"], "ts": t}

    # ---- the calendar: admins
    def decide(self, c, uni, n, body, token):
        """An admin accepts or refuses what waits. Accepting, they may correct it first: "data" is then the class as
        it goes online, and what was proposed is kept beside it (orig)."""
        adm = self.need_admin(c, uni, token)
        ok = body.get("ok")
        if not isinstance(ok, bool):
            raise Err(400, "Décision invalide")
        p = c.execute("SELECT * FROM proposals WHERE uni=? AND n=?", (uni, n)).fetchone()
        if not p:
            raise Err(404, "Proposition inconnue")
        if p["status"] != "p":
            raise Err(409, "Déjà traitée")
        target, blob, orig = p["target"], p["data"], None
        if ok and body.get("data") is not None:
            if p["kind"] == "del":
                raise Err(400, "Une suppression ne se corrige pas")
            data, asked = clean(body["data"]), json.loads(p["data"])
            if data != {k: asked.get(k, "") for k in FIELDS}:
                blob, orig = json.dumps(data, ensure_ascii=False, sort_keys=True), p["data"]
        if ok:
            try:
                target = self.apply(c, uni, p["kind"], target, blob)
            except Err:
                raise Err(409, "Ce cours n’existe plus : refusez la proposition")
        c.execute("UPDATE proposals SET status=?, target=?, data=?, orig=?, dec_by=?, dec_ts=? WHERE uni=? AND n=?",
                  ("a" if ok else "r", target, blob, orig, adm["id"], now(), uni, n))
        return {"status": "a" if ok else "r"}

    def count(self, c, uni, cid, body, token):
        """An admin writes how many people were at a class ({"n": 23}), corrects it, or takes it back ({"n": null}).
        Everyone reads the number. It is kept beside the class, not in it: it is not a change to the calendar."""
        adm = self.need_admin(c, uni, token)
        n = body.get("n")
        if not c.execute("SELECT 1 FROM classes WHERE id=? AND uni=?", (cid, uni)).fetchone():
            raise Err(404, "Ce cours n’existe plus")
        if n is None:
            c.execute("DELETE FROM counts WHERE class=?", (cid,))
        elif type(n) is not int or not 0 <= n <= 5000:
            raise Err(400, "Nombre invalide")
        else:
            c.execute("INSERT OR REPLACE INTO counts(class,uni,n,by,ts) VALUES(?,?,?,?,?)", (cid, uni, n, adm["id"], now()))
        return {"n": n}

    def undo_one(self, c, uni, p, adm):
        target = p["target"]
        if p["kind"] == "add":
            c.execute("DELETE FROM classes WHERE id=? AND uni=?", (target, uni))
        elif p["kind"] == "del":
            # the class comes back under its own id (ids are never given twice), so that
            # older changes to it can still be undone after this one
            if c.execute("SELECT 1 FROM classes WHERE id=?", (target,)).fetchone():
                raise Err(409, "Ce cours est déjà revenu")
            c.execute("INSERT INTO classes(id,uni,data) VALUES(?,?,?)", (target, uni, p["was"]))
        else:
            self.apply(c, uni, "edit", target, p["was"])
        c.execute("UPDATE proposals SET status='u', dec_by=?, dec_ts=? WHERE uni=? AND n=?",
                  (adm["id"], now(), uni, p["n"]))

    def undo(self, c, uni, n, token):
        """An admin takes back a change that was applied: the class returns to what it was before."""
        adm = self.need_admin(c, uni, token)
        p = c.execute("SELECT * FROM proposals WHERE uni=? AND n=?", (uni, n)).fetchone()
        if not p:
            raise Err(404, "Changement inconnu")
        if p["status"] != "a":
            raise Err(409, "Ce changement n’est pas en place")
        self.undo_one(c, uni, p, adm)
        return {"status": "u"}

    def rollback(self, c, uni, body, token):
        """The emergency rewind: undo every applied change from number `from` on, newest first.
        The calendar comes back exactly to what it was just before that change."""
        adm = self.need_admin(c, uni, token)
        first = body.get("from")
        if not isinstance(first, int) or isinstance(first, bool) or first < 1:
            raise Err(400, "Numéro invalide")
        undone, skipped = 0, []
        for p in c.execute("SELECT * FROM proposals WHERE uni=? AND status='a' AND n>=? ORDER BY n DESC",
                           (uni, first)).fetchall():
            try:
                self.undo_one(c, uni, p, adm)
                undone += 1
            except Err:
                skipped.append(p["n"])
        return {"undone": undone, "skipped": skipped}

    def set_places(self, c, uni, body, token):
        """The places of a university (« Atrium »): what the form offers before « Autre », and the tabs of the day grid.
        Any admin, no vote, one at a time: {"op": "add" | "remove", "place": "Muséum"}, or
        {"op": "rename", "place": "Grande Galerie", "to": "Muséum"}.

        A class keeps the place it was given, as a text: it is listed under a place of the same name as soon as
        there is one, and under « Ailleurs » again once that place is removed. The rooms of a removed place leave
        the list of rooms with it.

        A new name is written everywhere the old one was: on its classes, in its rooms, and in the history of
        changes, so that a change taken back later puts the class back in the place as it is called now."""
        self.need_admin(c, uni, token)
        op, name = body.get("op"), re.sub(r"\s+", " ", text(body.get("place", ""), LIMITS["place"], "lieu"))
        if op not in ("add", "remove", "rename") or not name:
            raise Err(400, "Lieu invalide")

        key = pkey
        u = c.execute("SELECT places,rooms,paused,perms FROM unis WHERE id=?", (uni,)).fetchone()
        places, rooms, paused, perms = (json.loads(u[k]) for k in ("places", "rooms", "paused", "perms"))
        there = [p for p in places if key(p) == key(name)]

        def home(room):  # the place a room of the list is in: the longest name it starts with
            fit = [p for p in places if key(room) == key(p) or key(room).startswith(key(p) + " ")]
            return max(fit, key=len, default=None)
        moved = 0
        if op == "add":
            if there:
                raise Err(409, "Ce lieu existe déjà")
            if key(name) in ("autre", "ailleurs"):  # the names the page gives to everything that is in no place
                raise Err(400, "Ce nom est déjà pris")
            if len(places) >= 40:
                raise Err(400, "Trop de lieux : 40 au plus")
            places.append(name)
        elif not there:
            raise Err(404, "Ce lieu n’est plus dans la liste")
        elif op == "rename":
            old, to = there[0], re.sub(r"\s+", " ", text(body.get("to", ""), LIMITS["place"], "lieu"))
            if not to:
                raise Err(400, "Il manque le nouveau nom")
            if to == old:
                raise Err(400, "Rien n’a changé")
            if key(to) in ("autre", "ailleurs"):
                raise Err(400, "Ce nom est déjà pris")
            if key(to) != key(old) and any(key(p) == key(to) for p in places):
                raise Err(409, "Ce lieu existe déjà")
            mine = {r for r in rooms if home(r) == old}  # "Grande Galerie 2" → "Muséum 2"
            rooms = [to + r[len(old):] if r in mine else r for r in rooms]
            paused = [to + r[len(old):] if r in mine else r for r in paused]
            perms = [to + r[len(old):] if r in mine else r for r in perms]
            places[places.index(old)] = to

            def renamed(blob):  # a class, or what a change holds of one, in the same writing as everywhere else
                d = json.loads(blob) if blob else None
                if not d or key(d.get("place", "")) != key(old) or d["place"] == to:
                    return None
                return json.dumps(dict(d, place=to), ensure_ascii=False, sort_keys=True)
            for r in c.execute("SELECT id,data FROM classes WHERE uni=?", (uni,)).fetchall():
                new = renamed(r["data"])
                if new:
                    c.execute("UPDATE classes SET data=? WHERE id=?", (new, r["id"]))
                    moved += 1
            for r in c.execute("SELECT n,data,was FROM proposals WHERE uni=?", (uni,)).fetchall():
                for col in ("data", "was"):
                    new = renamed(r[col])
                    if new:
                        c.execute(f"UPDATE proposals SET {col}=? WHERE uni=? AND n=?", (new, uni, r["n"]))
        else:
            rooms = [r for r in rooms if home(r) != there[0]]
            paused = [r for r in paused if r in rooms]
            perms = [r for r in perms if r in rooms]
            places.remove(there[0])
        c.execute("UPDATE unis SET places=?, rooms=?, paused=?, perms=? WHERE id=?", (
            json.dumps(places, ensure_ascii=False), json.dumps(rooms, ensure_ascii=False),
            json.dumps(paused, ensure_ascii=False), json.dumps(perms, ensure_ascii=False), uni))
        return {"places": places, "rooms": rooms, "paused": paused, "perms": perms, "moved": moved}

    def set_rooms(self, c, uni, body, token):
        """The rooms offered in the form and shown side by side in the day grid. Any admin, no vote.

        One action at a time, so two admins do not overwrite each other:
        {"op": "add" | "remove" | "pause" | "resume", "rooms": ["Atrium 249", ...]}.
        A paused room stays on the list but cannot be picked; classes already in it are untouched.

        {"op": "perm", "rooms": ["Atrium 253"]} makes those rooms permanence rooms: the day grid shows them apart, at
        the right, and the form offers them to the classes of the type « Permanence ». "unperm" ends it. The classes
        in them are untouched either way."""
        self.need_admin(c, uni, token)
        op, names = body.get("op"), body.get("rooms")
        if op not in ("add", "remove", "pause", "resume", "perm", "unperm") or not isinstance(names, list) or len(names) > 80:
            raise Err(400, "Liste de salles invalide")
        names = [r for r in (re.sub(r"\s+", " ", text(r, 60, "salle")) for r in names) if r]
        if not names:
            raise Err(400, "Il manque le nom de la salle")
        u = c.execute("SELECT rooms,paused,perms FROM unis WHERE id=?", (uni,)).fetchone()
        rooms, paused, asked = json.loads(u["rooms"]), json.loads(u["paused"]), {r.casefold() for r in names}
        perms = json.loads(u["perms"])
        if op == "add":
            for r in names:
                if r.casefold() not in {x.casefold() for x in rooms}:
                    rooms.append(r)
            if len(rooms) > 80:
                raise Err(400, "Trop de salles : 80 au plus")
        elif op == "remove":
            rooms = [r for r in rooms if r.casefold() not in asked]
        elif not asked <= {r.casefold() for r in rooms}:
            raise Err(404, "Cette salle n’est plus dans la liste")
        elif op in ("perm", "unperm"):
            perms = [r for r in perms if r.casefold() not in asked]
            if op == "perm":
                perms += [r for r in rooms if r.casefold() in asked]
        else:
            paused = [r for r in paused if r.casefold() not in asked]
            if op == "pause":
                paused += [r for r in rooms if r.casefold() in asked]
        paused = [r for r in rooms if r in paused]  # in the list's order; a removed room is no longer paused
        perms = [r for r in rooms if r in perms]    # nor a permanence room
        c.execute("UPDATE unis SET rooms=?, paused=?, perms=? WHERE id=?", (json.dumps(rooms, ensure_ascii=False),
                  json.dumps(paused, ensure_ascii=False), json.dumps(perms, ensure_ascii=False), uni))
        return {"rooms": rooms, "paused": paused, "perms": perms}

    # ---- who is an admin
    def settle(self, c, uni):
        """Close every open vote that has reached, or can no longer reach, a majority of active admins."""
        # a number nobody used in time is dead, and the person it was for is not an admin
        for a in c.execute("SELECT id FROM admins WHERE uni=? AND code IS NOT NULL AND code_until<?", (uni, now())).fetchall():
            c.execute("UPDATE admins SET status='refused', code=NULL WHERE id=?", (a["id"],))
            c.execute("UPDATE motions SET status='rejected' WHERE kind='add' AND target=? AND status='open'", (a["id"],))
        changed = True
        while changed:
            changed = False
            for m in c.execute("SELECT * FROM motions WHERE uni=? AND status='open' ORDER BY id", (uni,)).fetchall():
                yes, no = self.tally(c, m["id"])
                n = self.active(c, uni, m["body"])
                t = c.execute("SELECT role, status FROM admins WHERE id=?", (m["target"],)).fetchone()
                need = needed(m["kind"], m["body"], t["role"], n)
                if m["kind"] == "revoke" and t["status"] == "active" and self.active(c, uni, t["role"]) <= FLOOR[t["role"]]:
                    need = None  # their kind is at its smallest: the vote falls, until they are more again
                if need is not None and yes >= need:
                    if m["kind"] == "add":  # an admin once the number has made a link: nobody holds it before
                        c.execute("UPDATE admins SET status=CASE WHEN code IS NULL THEN 'active' ELSE 'invited' END "
                                  "WHERE id=?", (m["target"],))
                    else:
                        c.execute("UPDATE admins SET status='revoked', code=NULL WHERE id=?", (m["target"],))
                    c.execute("UPDATE motions SET status='passed' WHERE id=?", (m["id"],))
                    changed = True  # the number of members changed: count the other votes again
                    break
                if need is None or n - no < need:  # it can no longer be reached
                    if m["kind"] == "add":
                        c.execute("UPDATE admins SET status='refused', code=NULL WHERE id=?", (m["target"],))
                    c.execute("UPDATE motions SET status='rejected' WHERE id=?", (m["id"],))

    def motion(self, c, uni, body, token):
        adm = self.need_member(c, uni, token)
        kind, code, role = body.get("kind"), None, adm["role"]  # an admin proposes an admin, a com proposes a com
        if kind == "add":
            label = text(body.get("label", ""), 40, "nom")
            if not label:
                raise Err(400, "Il manque un nom")
            self.taken(c, uni, label, role)
            # No link is made here: the admin who proposes gets a number to pass on, shown once. The link is made
            # where the number is typed (see join), so nobody but the new admin ever sees it.
            code = "".join(secrets.choice("0123456789") for _ in range(CODE_DIGITS))
            target = c.execute("INSERT INTO admins(uni,label,token,status,ts,code,code_until,role) "
                               "VALUES(?,?,?,'pending',?,?,?,?)",
                               (uni, label, "none:" + secrets.token_hex(12), now(), code_hash(uni, code),
                                now() + CODE_DAYS * 86400000, role)).lastrowid
        elif kind == "revoke":
            target = body.get("target")
            t = c.execute(  # someone whose number is not used yet can be revoked too
                "SELECT role, status FROM admins WHERE id=? AND uni=? AND status IN('active','invited')",
                (target, uni)).fetchone() if isinstance(target, int) else None
            if not t:
                raise Err(404, "Personne inconnue")
            if t["status"] == "active" and self.active(c, uni, t["role"]) <= FLOOR[t["role"]]:
                raise Err(409, f"Il faut plus de {FLOOR[t['role']]} {ROLES[t['role']]} pour en révoquer : élisez d’abord quelqu’un")
            if c.execute("SELECT 1 FROM motions WHERE uni=? AND kind='revoke' AND target=? AND body=? AND status='open'",
                         (uni, target, role)).fetchone():
                raise Err(409, "Un vote est déjà en cours pour cette personne")
        else:
            raise Err(400, "Vote invalide")
        mid = c.execute("INSERT INTO motions(uni,kind,target,author,ts,body) VALUES(?,?,?,?,?,?)",
                        (uni, kind, target, adm["id"], now(), role)).lastrowid
        c.execute("INSERT INTO votes VALUES(?,?,1)", (mid, adm["id"]))  # proposing counts as voting for
        self.settle(c, uni)
        status = c.execute("SELECT status FROM motions WHERE id=?", (mid,)).fetchone()["status"]
        return {"id": mid, "status": status, "code": code}

    def tries(self, ip):
        """Ten wrong numbers in an hour from one internet address, and it waits. Answers what to call for a wrong one."""
        t = time.time()
        miss = [x for x in self.misses.get(ip, []) if t - x < 3600]
        if len(miss) >= CODE_TRIES:
            raise Err(429, "Trop d’essais, réessayez dans une heure", wait=int(3600 - (t - miss[0])) + 1)

        def wrong():
            if len(self.misses) > 5000:
                self.misses = {k: v for k, v in self.misses.items() if v and t - v[-1] < 3600}
            self.misses[ip] = miss + [t]
            raise Err(403, "Code inconnu, déjà utilisé ou trop ancien")
        return wrong

    def join(self, c, uni, body, ip):
        """The number an admin passed on makes a link, once: on the device of whoever types it."""
        self.uni(c, uni)
        wrong = self.tries(ip)
        self.settle(c, uni)
        code = typed(body)
        a = c.execute("SELECT * FROM admins WHERE uni=? AND code=? AND status IN('pending','invited')",
                      (uni, code_hash(uni, code))).fetchone() if code else None
        if not a:
            wrong()
        token = secrets.token_urlsafe(24)
        c.execute("UPDATE admins SET token=?, code=NULL, status=? WHERE id=?",
                  (sha(token), "active" if a["status"] == "invited" else "pending", a["id"]))
        self.settle(c, uni)
        return {"token": token, "label": a["label"], "active": a["status"] == "invited", "role": a["role"]}

    def vote(self, c, uni, mid, body, token):
        adm = self.need_member(c, uni, token)
        yes = body.get("yes")
        if not isinstance(yes, bool):
            raise Err(400, "Vote invalide")
        m = c.execute("SELECT status, body FROM motions WHERE id=? AND uni=?", (mid, uni)).fetchone()
        if not m:
            raise Err(404, "Vote inconnu")
        if m["body"] != adm["role"]:
            raise Err(403, f"Ce vote est celui des {ROLES[m['body']]}")
        if m["status"] != "open":
            raise Err(409, "Ce vote est clos")
        c.execute("INSERT OR REPLACE INTO votes VALUES(?,?,?)", (mid, adm["id"], int(yes)))
        self.settle(c, uni)
        return {"status": c.execute("SELECT status FROM motions WHERE id=?", (mid,)).fetchone()["status"]}

    # ---- the assembly of a university: who may change its constitution (CONSTITUTION.md, article 3)
    def law(self, c, uni):
        """The constitution of that university: its own once its assembly has changed it, the common one before."""
        return self.uni(c, uni)["law"] or law()

    def const(self, c, uni, token):
        return c.execute("SELECT * FROM consts WHERE token=? AND uni=? AND status='active'",
                         (sha(token), uni)).fetchone() if token else None

    def need_const(self, c, uni, token):
        self.uni(c, uni)
        a = self.const(c, uni, token)
        if not a:
            raise Err(403, "Réservé aux constituant·es")
        return a

    def asm_count(self, c, uni, body="const"):
        """How many vote in that body, in that university: its constituants, its admins or its coms."""
        if body == "const":
            return c.execute("SELECT COUNT(*) FROM consts WHERE uni=? AND status='active'", (uni,)).fetchone()[0]
        return self.active(c, uni, body)

    def asm_votes(self, c, m):
        """For each body that votes on it now: the voices of those in place, how many they are, how many it takes."""
        out = []
        for body in asm_bodies(m["kind"], m["stage"]):
            who = "consts a ON a.id=v.voter" if body == "const" else "admins a ON a.id=v.voter AND a.role=v.body"
            cast = [r["yes"] for r in c.execute(
                f"SELECT v.yes FROM act_votes v JOIN {who} WHERE v.act=? AND v.body=? AND a.status='active' AND a.uni=?",
                (m["id"], body, m["uni"]))]
            n = self.asm_count(c, m["uni"], body)
            out.append({"body": body, "yes": cast.count(1), "no": cast.count(0), "n": n,
                        "need": asm_needed(m["kind"], body, n)})
        return out

    def asm_settle(self, c, uni):
        """Close every open vote about that assembly that is won, or can no longer be."""
        for a in c.execute("SELECT id FROM consts WHERE uni=? AND code IS NOT NULL AND code_until<?", (uni, now())).fetchall():
            c.execute("UPDATE consts SET status='refused', code=NULL WHERE id=?", (a["id"],))  # a number nobody used in time
            c.execute("UPDATE acts SET status='rejected' WHERE target=? AND status='open'", (a["id"],))
        changed = True
        while changed:
            changed = False
            for m in c.execute("SELECT * FROM acts WHERE uni=? AND status='open' ORDER BY id", (uni,)).fetchall():
                votes = self.asm_votes(c, m)
                t = c.execute("SELECT status FROM consts WHERE id=?", (m["target"],)).fetchone()
                # at six nobody leaves: the vote falls, until someone has come in
                floor = m["kind"] == "revoke" and t["status"] == "active" and self.asm_count(c, uni) <= ASM_MIN
                if not floor and all(v["need"] is not None and v["yes"] >= v["need"] for v in votes):
                    if m["kind"] == "add" and not m["stage"]:  # the assembly proposes: now the admins and the coms vote
                        c.execute("UPDATE acts SET stage=1 WHERE id=?", (m["id"],))
                    else:
                        if m["kind"] == "add":  # in place once the number has made a link, as for an admin
                            c.execute("UPDATE consts SET status=CASE WHEN code IS NULL THEN 'active' ELSE 'invited' END "
                                      "WHERE id=?", (m["target"],))
                        elif m["kind"] == "revoke":
                            c.execute("UPDATE consts SET status='revoked', code=NULL WHERE id=?", (m["target"],))
                        c.execute("UPDATE acts SET status='passed' WHERE id=?", (m["id"],))
                    changed = True  # who votes changed: count the other votes again
                    break
                if floor or any(v["need"] is None or v["n"] - v["no"] < v["need"] for v in votes):
                    if m["kind"] == "add":
                        c.execute("UPDATE consts SET status='refused', code=NULL WHERE id=?", (m["target"],))
                    c.execute("UPDATE acts SET status='rejected' WHERE id=?", (m["id"],))

    def asm_act(self, c, m, body=None, voter=None):
        """One vote about the assembly, as seen by someone of that body (nobody: a reader, who votes on nothing)."""
        t = c.execute("SELECT label, code FROM consts WHERE id=?", (m["target"],)).fetchone()
        mine = c.execute("SELECT yes FROM act_votes WHERE act=? AND body=? AND voter=?", (m["id"], body, voter)).fetchone()
        is_open = m["status"] == "open"
        return {"id": m["id"], "kind": m["kind"], "label": t["label"] if t else "", "text": m["text"],
                "article": m["article"], "about": m["about"],  # a text: the article it changes, or 0 for a new one
                "by": m["author"], "status": m["status"], "stage": m["stage"], "why": m["why"],
                "ts": m["ts"], "used": t["code"] is None if t else True,  # the newcomer's number has made its link
                "votes": [dict(v, need=v["need"] or 0) for v in self.asm_votes(c, m)] if is_open else [],
                "mine": None if mine is None else bool(mine["yes"]),
                "can": is_open and body in asm_bodies(m["kind"], m["stage"])}  # theirs to vote, now

    def asm_members(self, c, uni):
        return c.execute("SELECT id,label,status FROM consts WHERE uni=? AND status IN('active','invited') ORDER BY id",
                         (uni,)).fetchall()

    def asm_state(self, c, uni, token):
        """The assembly's page, for everyone: the constitution of the university, what is proposed to change in it,
        and the names of all its members (article 4): constituants, admins and coms."""
        written = self.law(c, uni)
        self.asm_settle(c, uni)
        me = self.const(c, uni, token)
        names = {role: [r["label"] for r in c.execute(
            "SELECT label FROM admins WHERE uni=? AND role=? AND status='active' ORDER BY id", (uni, role))] for role in ROLES}
        return {"me": {"id": me["id"], "label": me["label"]} if me else None, "name": self.uni(c, uni)["name"],
                "n": self.asm_count(c, uni), "min": ASM_MIN, "law": written, "articles": titles(written),
                "members": [{"id": r["id"], "label": r["label"], "status": r["status"]} for r in self.asm_members(c, uni)],
                "admins": names["admin"], "coms": names["com"],
                "acts": [self.asm_act(c, m, "const" if me else None, me["id"] if me else None) for m in c.execute(
                    "SELECT * FROM acts WHERE uni=? ORDER BY status='open' DESC, id DESC LIMIT 60", (uni,)).fetchall()]}

    def asm_people(self, c, uni, me):
        """What an admin or a com sees of the assembly of their university: who is in it, and the votes that are theirs."""
        self.asm_settle(c, uni)
        n = self.asm_count(c, uni)
        return {"n": n, "min": ASM_MIN,
                # rev: they may ask for that one to leave
                "members": [{"id": r["id"], "label": r["label"], "status": r["status"],
                             "rev": r["status"] != "active" or n > ASM_MIN} for r in self.asm_members(c, uni)],
                "acts": [self.asm_act(c, m, me["role"], me["id"]) for m in c.execute(
                    "SELECT * FROM acts WHERE uni=? AND (kind='revoke' OR kind='add' AND stage=1) "
                    "ORDER BY status='open' DESC, id DESC LIMIT 20", (uni,)).fetchall()]}

    def asm_status(self, c, aid):
        return c.execute("SELECT status FROM acts WHERE id=?", (aid,)).fetchone()["status"]

    def asm_propose(self, c, uni, body, token):
        """A constituant proposes someone for the assembly, or a change to the constitution."""
        me = self.need_const(c, uni, token)
        self.asm_settle(c, uni)
        if self.asm_count(c, uni) < ASM_MIN:
            raise Err(409, "Il faut six constituant·es pour décider")
        kind, code, target, txt, article, about = body.get("kind"), None, None, "", None, ""
        if kind == "add":
            label = text(body.get("label", ""), 40, "nom")
            if not label:
                raise Err(400, "Il manque un nom")
            code = "".join(secrets.choice("0123456789") for _ in range(CODE_DIGITS))  # passed on, as for an admin
            target = c.execute("INSERT INTO consts(uni,label,token,status,ts,code,code_until) VALUES(?,?,?,'pending',?,?,?)",
                               (uni, label, "none:" + secrets.token_hex(12), now(), code_hash(f"{ASM}:{uni}", code),
                                now() + CODE_DAYS * 86400000)).lastrowid
        elif kind == "text":  # one article at a time: change that one, or add one
            article, heads = body.get("article"), titles(self.law(c, uni))
            if type(article) is not int or not 0 <= article <= len(heads):
                raise Err(400, "Il manque l’article")
            about = heads[article - 1] if article else ""
            txt = text(body.get("text", ""), ASM_TEXT, "texte")
            if not txt:
                raise Err(400, "Il manque le texte")
        else:
            raise Err(400, "Vote invalide")
        aid = c.execute("INSERT INTO acts(uni,kind,target,text,author,ts,article,about) VALUES(?,?,?,?,?,?,?,?)",
                        (uni, kind, target, txt, me["label"], now(), article, about)).lastrowid
        c.execute("INSERT INTO act_votes VALUES(?,'const',?,1)", (aid, me["id"]))  # proposing counts as voting for
        self.asm_settle(c, uni)
        return {"id": aid, "status": self.asm_status(c, aid), "code": code}

    def asm_revoke(self, c, uni, body, token):
        """An admin or a com asks for a constituant of their university to leave. The constituants never put each other out."""
        adm = self.need_member(c, uni, token)
        self.asm_settle(c, uni)
        target = body.get("target")
        t = c.execute("SELECT status FROM consts WHERE id=? AND uni=? AND status IN('active','invited')",
                      (target, uni)).fetchone() if type(target) is int else None
        if not t:
            raise Err(404, "Personne inconnue")
        if t["status"] == "active" and self.asm_count(c, uni) <= ASM_MIN:
            raise Err(409, "Il faut plus de six constituant·es pour en retirer : faites d’abord entrer quelqu’un")
        if c.execute("SELECT 1 FROM acts WHERE kind='revoke' AND target=? AND status='open'", (target,)).fetchone():
            raise Err(409, "Un vote est déjà en cours pour cette personne")
        aid = c.execute("INSERT INTO acts(uni,kind,target,author,ts) VALUES(?,'revoke',?,?,?)",
                        (uni, target, adm["label"], now())).lastrowid
        c.execute("INSERT INTO act_votes VALUES(?,?,?,1)", (aid, adm["role"], adm["id"]))
        self.asm_settle(c, uni)
        return {"id": aid, "status": self.asm_status(c, aid)}

    def asm_vote(self, c, uni, aid, body, token, member=False):
        """A constituant votes with their own link; an admin or a com (member) with theirs. Each in their university only."""
        me = self.need_member(c, uni, token) if member else self.need_const(c, uni, token)
        mine, yes = me["role"] if member else "const", body.get("yes")
        if not isinstance(yes, bool):
            raise Err(400, "Vote invalide")
        self.asm_settle(c, uni)
        m = c.execute("SELECT kind, stage, status FROM acts WHERE id=? AND uni=?", (aid, uni)).fetchone()
        if not m:
            raise Err(404, "Vote inconnu")
        if m["status"] != "open":
            raise Err(409, "Ce vote est clos")
        bodies = asm_bodies(m["kind"], m["stage"])
        if mine not in bodies:
            raise Err(403, "Ce vote est celui " + ("de l’assemblée" if "const" in bodies else "des admins et des coms"))
        c.execute("INSERT OR REPLACE INTO act_votes VALUES(?,?,?,?)", (aid, mine, me["id"], int(yes)))
        self.asm_settle(c, uni)
        return {"status": self.asm_status(c, aid)}

    def asm_join(self, c, uni, body, ip):
        """The number a constituant passed on makes a link, once, where it is typed (see join)."""
        self.uni(c, uni)
        wrong = self.tries(ip)
        self.asm_settle(c, uni)
        code = typed(body)
        a = c.execute("SELECT * FROM consts WHERE uni=? AND code=? AND status IN('pending','invited')",
                      (uni, code_hash(f"{ASM}:{uni}", code))).fetchone() if code else None
        if not a:
            wrong()
        token = secrets.token_urlsafe(24)
        c.execute("UPDATE consts SET token=?, code=NULL, status=? WHERE id=?",
                  (sha(token), "active" if a["status"] == "invited" else "pending", a["id"]))
        self.asm_settle(c, uni)
        return {"token": token, "label": a["label"], "active": a["status"] == "invited", "role": "const"}

    def owner_const_left(self, c, uni):
        """How many constituants may still be named there: the first six, and none after."""
        return max(ASM_MIN - c.execute("SELECT COUNT(*) FROM consts WHERE uni=? AND named=1", (uni,)).fetchone()[0], 0)

    def owner_const(self, c, uni, body, token):
        """The owner types in the first six constituants of a university."""
        self.need_owner(c, token)
        self.uni(c, uni)
        label = text(body.get("label", ""), 40, "nom")
        if not label:
            raise Err(400, "Il manque un nom")
        if not self.owner_const_left(c, uni):
            raise Err(409, "Les six premier·es sont nommé·es : la suite est à l’assemblée")
        new_token = secrets.token_urlsafe(24)
        c.execute("INSERT INTO consts(uni,label,token,status,ts,named) VALUES(?,?,?,'active',?,1)",
                  (uni, label, sha(new_token), now()))
        self.asm_settle(c, uni)
        return {"token": new_token, "role": "const"}

    def owner_act(self, c, aid, body, token):
        """What becomes of a change an assembly voted: the owner applies it, and the constitution of that university
        is rewritten; or refuses it and says why."""
        self.need_owner(c, token)
        m = c.execute("SELECT * FROM acts WHERE id=? AND kind='text'", (aid,)).fetchone()
        if not m:
            raise Err(404, "Proposition inconnue")
        if m["status"] != "passed":
            raise Err(409, "Cette proposition n’attend rien")
        applied, why = body.get("applied"), text(body.get("why", ""), 300, "raison")
        if not isinstance(applied, bool):
            raise Err(400, "Réponse invalide")
        if not applied and not why:
            raise Err(400, "Il manque la raison")
        if applied:
            written = self.law(c, m["uni"])
            if m["article"] is None or m["article"] > len(titles(written)):
                raise Err(409, "Cet article n’existe pas")
            c.execute("UPDATE unis SET law=? WHERE id=?", (amend(written, m["article"], m["text"]), m["uni"]))
        status = "applied" if applied else "refused"
        c.execute("UPDATE acts SET status=?, why=? WHERE id=?", (status, "" if applied else why, aid))
        return {"status": status}

    # ---- owner
    def owner_state(self, c, token):
        self.need_owner(c, token)
        out = []
        for r in c.execute("SELECT * FROM unis ORDER BY name").fetchall():
            self.asm_settle(c, r["id"])
            out.append({"id": r["id"], "name": r["name"], "places": json.loads(r["places"]),
                        "admins": self.active(c, r["id"]), "coms": self.active(c, r["id"], "com"),
                        "consts": self.asm_count(c, r["id"]), "left": {"const": self.owner_const_left(c, r["id"])},  # the first six still to name; admins and coms: as many as named
                        # what its assembly voted, and waits to be applied
                        "acts": [{"id": m["id"], "text": m["text"], "by": m["author"], "article": m["article"],
                                  "about": m["about"]} for m in c.execute(
                            "SELECT * FROM acts WHERE uni=? AND kind='text' AND status='passed' ORDER BY id", (r["id"],))]})
        moved = self.stored(c, "moved")
        return {"unis": [u for u in out if u["id"] not in moved],
                "links": [{"name": k, "url": v} for k, v in sorted(self.stored(c, "links").items())],
                "asks": [dict(r) for r in c.execute("SELECT * FROM asks ORDER BY id")],
                "retours": [dict(r) for r in c.execute(
                    "SELECT r.id, r.uni, r.ts, r.text, r.done, COALESCE(a.label,'') AS by, COALESCE(a.role,'') AS role "
                    "FROM retours r LEFT JOIN admins a ON a.id=r.author ORDER BY r.id")]}

    def new_uni(self, c, name, places=()):
        """A university and its places. Command line only (see --new-uni): one is opened by an update of the site,
        which its keeper reads over, never from the site itself."""
        name, places = text(name, 60, "nom"), list(places) if isinstance(places, (list, tuple)) else None
        if not name or places is None or len(places) > 12:
            raise Err(400, "Université invalide")
        places = [p for p in (text(p, 60, "lieu") for p in places) if p]
        slug = slugify(name)
        if not slug or slug in ("api", "fonts", "maj", "static", ASM):
            raise Err(400, "Nom invalide")
        if c.execute("SELECT 1 FROM unis WHERE id=?", (slug,)).fetchone():
            raise Err(409, "Cette université existe déjà")
        c.execute("INSERT INTO unis(id,name,places) VALUES(?,?,?)", (slug, name, json.dumps(places, ensure_ascii=False)))
        return {"id": slug}

    def import_classes(self, c, uni, rows):
        """Put classes straight into the calendar (command line only, see --import)."""
        self.uni(c, uni)
        if not isinstance(rows, list):
            raise Err(400, "Le fichier doit contenir une liste de cours")
        for row in rows:
            c.execute("INSERT INTO classes(uni,data) VALUES(?,?)",
                      (uni, json.dumps(clean(row), ensure_ascii=False, sort_keys=True)))
        return len(rows)

    def owner_name(self, c, uni, body, token):
        """A university starts: the owner types in its first admins and coms.
        After that, they vote among themselves."""
        self.need_owner(c, token)
        self.uni(c, uni)
        label, role = text(body.get("label", ""), 40, "nom"), body.get("role", "admin")
        if not label or role not in ROLES:
            raise Err(400, "Il manque un nom")
        self.taken(c, uni, label, role)
        new_token = secrets.token_urlsafe(24)
        c.execute("INSERT INTO admins(uni,label,token,status,ts,role,named) VALUES(?,?,?,'active',?,?,1)",
                  (uni, label, sha(new_token), now(), role))
        self.settle(c, uni)
        return {"token": new_token, "role": role}


def qr_rows(query):
    """The QR code of the text in ?t=…, one string of 0 and 1 per row."""
    t = (query.get("t") or [""])[0]
    if not t:
        raise Err(400, "Il manque le texte")
    return {"rows": ["".join(map(str, row)) for row in qr(t)]}


ROUTES = [
    ("GET", r"/api/unis", lambda app, c, r: app.unis(c)),
    ("POST", r"/api/asks", lambda app, c, r: app.ask(c, r.body, r.ip)),
    ("POST", rf"/api/u/({SLUG})/retours", lambda app, c, r: app.retour(c, r.arg[0], r.body, r.token)),
    ("POST", r"/api/owner/retours/(\d{1,9})", lambda app, c, r: app.owner_retour(c, int(r.arg[0]), r.body, r.token)),
    ("POST", r"/api/owner/links", lambda app, c, r: app.owner_link(c, r.body, r.token)),
    ("POST", r"/api/owner/asks/(\d{1,9})", lambda app, c, r: app.owner_ask(c, int(r.arg[0]), r.token)),
    ("GET", r"/api/qr", lambda app, c, r: qr_rows(r.query)),
    # the calendar
    ("GET", rf"/api/u/({SLUG})/state", lambda app, c, r: app.state(c, r.arg[0], r.token)),
    ("POST", rf"/api/u/({SLUG})/proposals", lambda app, c, r: app.propose(c, r.arg[0], r.body, r.token, r.ip)),
    ("POST", rf"/api/u/({SLUG})/proposals/(\d{{1,9}})/decide",
     lambda app, c, r: app.decide(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/proposals/(\d{{1,9}})/undo",
     lambda app, c, r: app.undo(c, r.arg[0], int(r.arg[1]), r.token)),
    ("POST", rf"/api/u/({SLUG})/classes/(\d{{1,9}})/count",
     lambda app, c, r: app.count(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/rollback", lambda app, c, r: app.rollback(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/places", lambda app, c, r: app.set_places(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/rooms", lambda app, c, r: app.set_rooms(c, r.arg[0], r.body, r.token)),
    # the wall
    ("GET", rf"/api/u/({SLUG})/wall", lambda app, c, r: app.wall(c, r.arg[0], r.token)),
    ("GET", rf"/api/u/({SLUG})/search", lambda app, c, r: app.search(c, r.arg[0], r.query)),
    ("GET", rf"/api/u/({SLUG})/stats", lambda app, c, r: app.stats(c, r.arg[0])),
    ("POST", rf"/api/u/({SLUG})/visit", lambda app, c, r: app.visit(c, r.arg[0], r.body, r.ip)),
    ("GET", rf"/api/u/({SLUG})/items/(\d{{1,9}})", lambda app, c, r: app.item(c, r.arg[0], int(r.arg[1]), r.token)),
    ("POST", rf"/api/u/({SLUG})/files", lambda app, c, r: app.upload(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/items", lambda app, c, r: app.save(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/items/(\d{{1,9}})",
     lambda app, c, r: app.save(c, r.arg[0], r.body, r.token, int(r.arg[1]))),
    ("POST", rf"/api/u/({SLUG})/items/(\d{{1,9}})/delete",
     lambda app, c, r: app.delete(c, r.arg[0], int(r.arg[1]), r.token)),
    ("POST", rf"/api/u/({SLUG})/items/(\d{{1,9}})/restore",
     lambda app, c, r: app.restore(c, r.arg[0], int(r.arg[1]), r.token)),
    ("POST", rf"/api/u/({SLUG})/items/(\d{{1,9}})/purge",
     lambda app, c, r: app.purge(c, r.arg[0], int(r.arg[1]), r.token)),
    ("POST", rf"/api/u/({SLUG})/log/(\d{{1,9}})/revert",
     lambda app, c, r: app.revert(c, r.arg[0], int(r.arg[1]), r.token)),
    # the working groups
    ("GET", rf"/api/u/({SLUG})/teams", lambda app, c, r: app.teams(c, r.arg[0], r.token)),
    ("POST", rf"/api/u/({SLUG})/teams/mine", lambda app, c, r: app.teams_mine(c, r.arg[0], r.body)),
    ("POST", rf"/api/u/({SLUG})/teams", lambda app, c, r: app.team_save(c, r.arg[0], r.body, r.token, r.ip)),
    ("POST", rf"/api/u/({SLUG})/teams/(\d{{1,9}})",
     lambda app, c, r: app.team_save(c, r.arg[0], r.body, r.token, r.ip, int(r.arg[1]))),
    ("POST", rf"/api/u/({SLUG})/teams/(\d{{1,9}})/decide",
     lambda app, c, r: app.team_decide(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/teams/(\d{{1,9}})/delete",
     lambda app, c, r: app.team_delete(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/teams/(\d{{1,9}})/key",
     lambda app, c, r: app.team_key(c, r.arg[0], int(r.arg[1]), r.token)),
    # the box of ideas
    ("GET", rf"/api/u/({SLUG})/ideas", lambda app, c, r: app.ideas(c, r.arg[0], r.token)),
    ("POST", rf"/api/u/({SLUG})/ideas", lambda app, c, r: app.idea_save(c, r.arg[0], r.body, r.token, r.ip)),
    ("POST", rf"/api/u/({SLUG})/ideas/(\d{{1,9}})/vote", lambda app, c, r: app.idea_vote(c, r.arg[0], int(r.arg[1]), r.ip)),
    ("POST", rf"/api/u/({SLUG})/ideas/(\d{{1,9}})/decide",
     lambda app, c, r: app.idea_decide(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/contact", lambda app, c, r: app.set_contact(c, r.arg[0], r.body, r.token)),
    # admins and the owner
    ("POST", rf"/api/u/({SLUG})/motions", lambda app, c, r: app.motion(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/join", lambda app, c, r: app.join(c, r.arg[0], r.body, r.ip)),
    ("POST", rf"/api/u/({SLUG})/motions/(\d{{1,9}})/vote",
     lambda app, c, r: app.vote(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    # the assembly of a university: its page, its constituants (their own link), its admins and its coms (theirs)
    ("GET", rf"/api/u/({SLUG})/assembly", lambda app, c, r: app.asm_state(c, r.arg[0], r.token)),
    ("POST", rf"/api/u/({SLUG})/assembly/acts", lambda app, c, r: app.asm_propose(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/assembly/acts/(\d{{1,9}})/vote",
     lambda app, c, r: app.asm_vote(c, r.arg[0], int(r.arg[1]), r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/assembly/join", lambda app, c, r: app.asm_join(c, r.arg[0], r.body, r.ip)),
    ("POST", rf"/api/u/({SLUG})/assembly", lambda app, c, r: app.asm_revoke(c, r.arg[0], r.body, r.token)),
    ("POST", rf"/api/u/({SLUG})/assembly/(\d{{1,9}})/vote",
     lambda app, c, r: app.asm_vote(c, r.arg[0], int(r.arg[1]), r.body, r.token, member=True)),
    ("POST", rf"/api/owner/unis/({SLUG})/assembly", lambda app, c, r: app.owner_const(c, r.arg[0], r.body, r.token)),
    ("POST", r"/api/owner/assembly/(\d{1,9})", lambda app, c, r: app.owner_act(c, int(r.arg[0]), r.body, r.token)),
    ("GET", r"/api/owner", lambda app, c, r: app.owner_state(c, r.token)),
    ("POST", rf"/api/owner/unis/({SLUG})/(?:name|first-admin)",  # first-admin: its name before the coms
     lambda app, c, r: app.owner_name(c, r.arg[0], r.body, r.token)),
]
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "font-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def page(name, title, desc, listed=True):
    """A page, with its title and description filled in (everything else happens in the browser).
    Search engines may list the site. Not listed: an address they are asked to leave out, because it
    leads nowhere (an unknown university, a text that is gone) or is of no use in results (the QR poster,
    the page of something that is only a link)."""
    e = html.escape
    head = (f'<title>{e(title)}</title>\n<meta name="description" content="{e(desc)}">\n'
            f'<meta property="og:title" content="{e(title)}">\n<meta property="og:description" content="{e(desc)}">\n'
            '<meta property="og:site_name" content="Univpop">\n<meta property="og:type" content="website">'
            + ('' if listed else '\n<meta name="robots" content="noindex">'))
    return (HERE / name).read_text(encoding="utf-8").replace("<title>Univpop</title>", head, 1).encode()


def make_handler(app, trust_proxy=False, quiet=False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "univpop"

        def log_message(self, fmt, *args):
            if not quiet:
                super().log_message(fmt, *args)

        def send(self, status, payload, ctype="application/json; charset=utf-8", cache="no-store", location=None, more=()):
            """payload: bytes, something to send as JSON, or an open file (sent piece by piece: a PDF is never held whole)."""
            file = payload if hasattr(payload, "fileno") else None
            data = b"" if file else payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(os.fstat(file.fileno()).st_size if file else len(data)))
            self.send_header("Cache-Control", cache)
            if location:
                self.send_header("Location", location)
            for k, v in more:
                self.send_header(k, v)
            if ctype.startswith("application/json"):  # engines read these to draw the pages, but must not list them
                self.send_header("X-Robots-Tag", "noindex")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype != "application/pdf":  # the page's rules are not for the browser's PDF reader
                self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(file, self.wfile) if file else self.wfile.write(data)

        def send_pdf(self, uni, iid):
            """Always the PDF that is online now: the browser keeps a copy, and asks each time whether it is still the one."""
            try:
                h, title = app.tx(lambda c: app.pdf(c, uni, iid))
                file = app.pdf_path(h).open("rb")
            except (Err, OSError):  # no such thing online, or the file is not on the disk
                return self.send(404, {"error": "Page inconnue"})
            with file:
                tag = f'"{h}"'
                if self.headers.get("If-None-Match") == tag:
                    return self.send(304, b"", "application/pdf", cache="no-cache", more=[("ETag", tag)])
                name = urllib.parse.quote(title.replace("/", "-") + ".pdf", safe="")
                self.send(200, file, "application/pdf", cache="no-cache", more=[
                    ("ETag", tag), ("Content-Disposition", f"inline; filename=\"{uni}-{iid}.pdf\"; filename*=UTF-8''{name}")])

        def handle_any(self, method):
            path, _, query = self.path.split("#", 1)[0].partition("?")
            if not path.startswith("/api/"):
                if method == "GET" and path == "/robots.txt":  # the classes stay out of search results: only the pages are listed
                    return self.send(200, b"User-agent: *\nDisallow: /api/u/*/state\n", "text/plain; charset=utf-8",
                                     cache="public, max-age=3600")
                if method == "GET" and path in ("/icon.png", "/apple-touch-icon.png"):  # the logo, for a phone's home screen
                    return self.send(200, (HERE / "icon.png").read_bytes(), "image/png", cache="public, max-age=86400")
                font = re.fullmatch(r"/fonts/([a-z0-9-]+\.woff2)", path)
                if method == "GET" and font and (HERE / "fonts" / font.group(1)).is_file():
                    return self.send(200, (HERE / "fonts" / font.group(1)).read_bytes(), "font/woff2",
                                     cache="public, max-age=31536000, immutable")
                # what the last update brought, for the admins (maj/maj.json, written with each update) and its pictures
                note = re.fullmatch(r"/maj/([a-z0-9-]+\.(json|jpg))", path)
                if method == "GET" and note and (HERE / "maj" / note.group(1)).is_file():
                    return self.send(200, (HERE / "maj" / note.group(1)).read_bytes(),
                                     "image/jpeg" if note.group(2) == "jpg" else "application/json; charset=utf-8",
                                     cache="public, max-age=300")
                gone = re.match(rf"/({SLUG})(/.*)?$", path)
                if gone and gone.group(1) in app.away:  # it moved to its own server: the same page, over there
                    if method != "GET":
                        return self.send(404, {"error": "Page inconnue"})
                    return self.send(302, b"", "text/plain", location=app.away[gone.group(1)] + path + (
                        "?" + query if re.fullmatch(r"[A-Za-z0-9=&%._~+-]{1,200}", query) else ""))
                if method == "GET" and path == "/" and query != "nouvelle":  # a single university: go straight to it
                    unis = app.tx(app.here)
                    if len(unis) == 1:
                        return self.send(302, b"", "text/plain", location="/" + unis[0]["id"])
                pdf = re.fullmatch(rf"/({SLUG})/(\d{{1,9}})\.pdf", path)  # the PDF of what is at /jussieu/12
                if method == "GET" and pdf:
                    return self.send_pdf(pdf.group(1), int(pdf.group(2)))
                # the calendar as a file, for a phone's own calendar: all of it, or one class
                ics = re.fullmatch(rf"/({SLUG})/(?:calendrier|cours/(\d{{1,9}}))\.ics", path)
                if method == "GET" and ics:
                    try:
                        body = app.tx(lambda c: app.ics(c, ics.group(1), int(ics.group(2)) if ics.group(2) else None))
                    except Err as e:
                        return self.send(e.status, {"error": e.msg})
                    return self.send(200, body, "text/calendar; charset=utf-8", cache="public, max-age=300", more=[
                        ("Content-Disposition", f"inline; filename=\"univpop-{ics.group(1)}.ics\"")])
                # the pages: the home, a university's wall (/jussieu), one of its texts (/jussieu/12), its calendar, one class
                m = re.fullmatch(rf"/(?:({SLUG})(?:/(\d{{1,9}}|calendrier|{ASM}|cours/\d{{1,9}}))?)?/?", path)
                if method == "GET" and m:
                    one = (m.group(2) or "").startswith("cours/") and int(m.group(2)[6:])  # /jussieu/cours/12: the calendar, opened on it
                    cal, asm = m.group(2) == "calendrier" or bool(one), m.group(2) == ASM  # its assembly: /jussieu/assemblee
                    title, desc, found = app.tx(lambda c: app.head(
                        c, m.group(1), 0 if cal or asm else int(m.group(2) or 0), cal, asm, one or 0))
                    return self.send(200, page("calendrier.html" if cal else "index.html", title, desc,
                                               listed=found and query not in ("qr", "code")), "text/html; charset=utf-8")
                return self.send(404, {"error": "Page inconnue"})
            try:
                auth = self.headers.get("Authorization", "")
                self.token = auth[7:].strip() if auth.startswith("Bearer ") else ""
                fwd = self.headers.get("X-Forwarded-For", "") if trust_proxy else ""
                self.ip = fwd.split(",")[-1].strip() or self.client_address[0]
                self.body, self.query = {}, urllib.parse.parse_qs(query)
                gone = re.match(rf"/api/u/({SLUG})/", path)
                if gone and gone.group(1) in app.away:  # nothing of it is read or changed here any more
                    raise Err(410, "Cette université a déménagé", url=app.away[gone.group(1)])
                if method == "POST":
                    size = int(self.headers.get("Content-Length") or 0)
                    pdf = re.fullmatch(rf"/api/u/({SLUG})/files", path)  # a PDF, sent as it is
                    long = re.fullmatch(rf"/api/u/{SLUG}/items(?:/\d{{1,9}})?", path)  # a text of the wall
                    if pdf:  # ten million bytes are only read from a com
                        app.tx(lambda c: app.need_com(c, pdf.group(1), self.token))
                    if not 0 <= size <= (FILE_MAX if pdf else MAX_POST if long else MAX_POST_SHORT):
                        raise Err(413, "PDF trop lourd : 10 Mo au plus" if pdf else "Message trop long")
                    self.body = self.rfile.read(size)
                    if not pdf:
                        try:
                            self.body = json.loads(self.body or b"{}")
                        except ValueError:
                            raise Err(400, "Message illisible")
                        if not isinstance(self.body, dict):
                            raise Err(400, "Message illisible")
                for verb, pattern, fn in ROUTES:
                    m = re.fullmatch(pattern, path)
                    if m and verb == method:
                        self.arg = m.groups()
                        return self.send(200, app.tx(lambda c: fn(app, c, self)))
                raise Err(404, "Adresse inconnue")
            except Err as e:
                self.send(e.status, {"error": e.msg, **e.extra})
            except Exception:  # never leak internals
                self.send(500, {"error": "Erreur du serveur"})
                raise

        def do_GET(self):
            self.handle_any("GET")

        def do_HEAD(self):  # engines and link checkers ask for the headers alone
            self.handle_any("GET")

        def do_POST(self):
            self.handle_any("POST")

    return Handler


def make_server(app, host="127.0.0.1", port=8000, **kw):
    class Server(ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = 128  # many people arriving at the same second must not be turned away

    return Server((host, port), make_handler(app, **kw))


def backup(db_path, folder, keep=60):
    """A dated copy of everything, safe to take while the site runs. Keeps the newest `keep`.
    The PDFs are copied once each, in the folder "pdf": every one a kept copy points to, and no other."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"calendrier-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.sqlite"
    src, dst = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True), sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    for old in sorted(folder.glob("calendrier-*.sqlite"))[:-keep]:
        old.unlink()
    held = set()
    for copy in folder.glob("calendrier-*.sqlite"):
        con = sqlite3.connect(f"file:{copy.resolve()}?mode=ro", uri=True)
        try:
            held |= {r[0] for r in con.execute("SELECT hash FROM files")}
        except sqlite3.Error:  # a copy from before the PDFs
            pass
        finally:
            con.close()
    live, kept = Path(db_path).with_suffix(".files"), folder / "pdf"
    for h in held:
        if not (kept / f"{h}.pdf").is_file() and (live / f"{h}.pdf").is_file():
            kept.mkdir(exist_ok=True)
            shutil.copyfile(live / f"{h}.pdf", kept / f"{h}.part")
            (kept / f"{h}.part").replace(kept / f"{h}.pdf")
    for f in kept.glob("*.pdf"):
        if f.stem not in held:
            f.unlink()
    return out


def export_uni(db_path, uni, out):
    """One university taken out of this server, to start a server of its own: a copy of the database where nothing
    of the others is left, and its PDFs beside it. Every number and every member's link stays what it was.
    The copy has no owner: the server that opens it prints a new owner link."""
    out = Path(out)
    if out.exists() or out.with_suffix(".files").exists():
        raise Err(409, f"{out} existe déjà")
    src = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)
    try:
        if not src.execute("SELECT 1 FROM unis WHERE id=?", (uni,)).fetchone():
            raise Err(404, "Université inconnue")
        dst = sqlite3.connect(out)
        try:
            src.backup(dst)
            dst.isolation_level = None
            for (t,) in dst.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                cols = [r[1] for r in dst.execute(f"PRAGMA table_info({t})")]
                if t == "unis":
                    dst.execute("DELETE FROM unis WHERE id<>?", (uni,))
                elif "uni" in cols:
                    dst.execute(f"DELETE FROM {t} WHERE uni<>?", (uni,))
                elif t == "asks":
                    dst.execute("DELETE FROM asks")
                elif t == "meta":
                    dst.execute("DELETE FROM meta WHERE k<>'contacts'")
                elif t not in ("votes", "act_votes", "sqlite_sequence"):  # a table added since: it must be sorted here first
                    raise Err(500, f"Table inconnue : {t}")
            dst.execute("DELETE FROM votes WHERE motion NOT IN (SELECT id FROM motions)")
            dst.execute("DELETE FROM act_votes WHERE act NOT IN (SELECT id FROM acts)")
            dst.execute("VACUUM")  # what was erased is not left readable in the file
            hashes = [r[0] for r in dst.execute("SELECT hash FROM files")]
        except BaseException:
            dst.close()
            out.unlink(missing_ok=True)
            raise
        dst.close()
    finally:
        src.close()
    live, kept = Path(db_path).with_suffix(".files"), out.with_suffix(".files")
    for h in hashes:
        if (live / f"{h}.pdf").is_file():
            kept.mkdir(exist_ok=True)
            shutil.copyfile(live / f"{h}.pdf", kept / f"{h}.pdf")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", default=str(HERE / "data.sqlite"))
    ap.add_argument("--trust-proxy", action="store_true",
                    help="read the visitor's address from X-Forwarded-For (only behind your own reverse proxy)")
    ap.add_argument("--reset-owner", action="store_true", help="replace the owner link with a new one")
    ap.add_argument("--import", dest="load", nargs=2, metavar=("UNI", "FILE"),
                    help="add the classes of a JSON file to a university's calendar, then stop")
    ap.add_argument("--new-uni", nargs="+", metavar=("NAME", "PLACE"),
                    help="open a university with the places of its calendar, then stop: --new-uni Nanterre 'Bât. A' Pelouse")
    ap.add_argument("--init", action="store_true",
                    help="open the database, bring it up to date, print the owner link if it has none, then stop")
    ap.add_argument("--rename-uni", nargs=2, metavar=("UNI", "NAME"),
                    help="change the name the pages show (its address stays), then stop: --rename-uni saclay 'Paris-Saclay'")
    ap.add_argument("--link", nargs=2, metavar=("NAME", "URL"),
                    help="list a university that lives on another server, then stop: --link Saclay https://saclay.univpop.fr")
    ap.add_argument("--unlink", metavar="NAME", help="take it off the list, then stop")
    ap.add_argument("--export-uni", nargs=2, metavar=("UNI", "FILE"),
                    help="write one university alone to a new database, to start its own server, then stop")
    ap.add_argument("--moved", nargs="+", metavar=("UNI", "URL"),
                    help="its pages here now send people to that address, then stop (restart the site after). "
                         "Without an address: it is back here")
    ap.add_argument("--visits", nargs="+", metavar=("UNI", "DAY=N"),
                    help="write the visitors of past days, counted elsewhere, then stop: --visits jussieu 2026-11-13=1230")
    ap.add_argument("--backup", metavar="FOLDER", help="save a dated copy of everything in this folder, then stop")
    args = ap.parse_args()
    if args.backup:
        if not Path(args.db).is_file():
            raise SystemExit("Rien à sauvegarder pour l’instant")
        print(f"Sauvegarde : {backup(args.db, args.backup)}")
        return
    if args.export_uni:
        try:
            print(f"Écrit : {export_uni(args.db, *args.export_uni)}")
        except Err as e:
            raise SystemExit(f"Rien n’a été écrit : {e.msg}")
        return
    try:
        app = App(args.db, reset_owner=args.reset_owner, first=args.new_uni)
    except Err as e:
        raise SystemExit(f"Rien n’a été ajouté : {e.msg}")
    if app.new_owner_key:  # new database, or --reset-owner: this is the only time the key is known
        print("\nLien propriétaire — affiché une seule fois, gardez-le secret :")
        print(f"  http://{args.host}:{args.port}/#owner={app.new_owner_key}\n", flush=True)
    if args.visits:
        try:
            done = app.tx(lambda c: app.past_visits(c, args.visits[0], args.visits[1:]))
        except Err as e:
            raise SystemExit(f"Rien n’a été écrit : {e.msg}")
        print(f"{done} jour{'s' if done > 1 else ''} écrit{'s' if done > 1 else ''} pour {args.visits[0]}")
        return
    if args.init:
        return
    if app.first_made:
        print(f"Université ajoutée : /{app.first_made}")
        return
    if args.link or args.unlink or args.moved or args.rename_uni:
        try:
            if args.rename_uni:
                print(f"/{args.rename_uni[0]} : {app.tx(lambda c: app.rename(c, *args.rename_uni))}")
            if args.link:
                print(f"Lié : {app.tx(lambda c: app.link(c, *args.link))}")
            if args.unlink:
                print(f"Lien retiré : {app.tx(lambda c: app.link(c, args.unlink))}")
            if args.moved:
                app.tx(lambda c: app.move(c, args.moved[0], args.moved[1] if len(args.moved) > 1 else None))
                print(f"{args.moved[0]} : " + (f"renvoie vers {args.moved[1]}" if len(args.moved) > 1 else "de retour ici")
                      + ". Redémarrez le site : sudo systemctl restart univpop")
        except Err as e:
            raise SystemExit(f"Rien n’a été changé : {e.msg}")
        return
    if args.new_uni:
        try:
            made = app.tx(lambda c: app.new_uni(c, args.new_uni[0], args.new_uni[1:]))
        except Err as e:
            raise SystemExit(f"Rien n’a été ajouté : {e.msg}")
        print(f"Université ajoutée : /{made['id']}")
        return
    if args.load:
        try:
            rows = json.loads(Path(args.load[1]).read_text(encoding="utf-8"))
            print(f"{app.tx(lambda c: app.import_classes(c, args.load[0], rows))} cours ajoutés à {args.load[0]}")
        except Err as e:
            raise SystemExit(f"Rien n’a été ajouté : {e.msg}")
        return
    print(f"Univpop sur http://{args.host}:{args.port}/", flush=True)
    make_server(app, args.host, args.port, trust_proxy=args.trust_proxy).serve_forever()


if __name__ == "__main__":
    main()
