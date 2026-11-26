#!/usr/bin/env python3
"""Copies a Linktree page to a university's wall: its links, and its PDFs, which the site keeps from then on.

    python3 import_linktree.py jussieu.deter 'https://univpop.fr/jussieu#com=…'

The first word is the name of the Linktree (linktr.ee/jussieu.deter), the second the link of a com of the
university (the wall is the coms': an admin's link posts nothing). Run it once, from any computer with Python. Standard library only.

- A PDF becomes a compte rendu when its name or its group says so ("AG", "CR", "compte rendu"),
  an article otherwise. Its date is read in its name ("AG du 13/11/2026"), its group is the group
  it was in on the Linktree. The file itself is copied: nothing is left on Linktree.
- Every other link becomes a link, a little more important than the PDFs, so that it sits above them.
- A link to the site itself is left out: the calendar is one of its tabs.
- What is already on the wall is not added twice: it is safe to run it again.
"""
import datetime
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")
DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
MINUTES = re.compile(r"\b(ags?|crs?|comptes?[- ]rendus?)\b", re.I)
LINK, PDF = 4, 2  # importance


def cut(s, limit):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= limit else s[:limit - 1].rsplit(" ", 1)[0] + "…"


def group_name(title):
    """ "Comptes-rendus des AGs étudiantes" is listed under « Comptes rendus » already: "AGs étudiantes". """
    short = re.sub(r"^\s*(comptes?[- ]rendus?|crs?)\s+(des|du|de la|de l[’']|de|d[’'])\s*", "", title or "", flags=re.I)
    short = short.strip() or (title or "").strip()
    return cut(short[:1].upper() + short[1:], 40)


def dated(title, today):
    """ "AG du 02/11/2026 (16h)" → ("AG du 2 novembre (16h)", "2026-11-02"). Without a date: today. """
    m = DATE.search(title)
    try:
        day = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except (AttributeError, ValueError):
        return title, today
    words = f"{'1er' if day.day == 1 else day.day} {MONTHS[day.month - 1]}"
    return title[:m.start()] + words + title[m.end():], day.isoformat()


def read(page):
    """The links of a Linktree page, in its order: (title, address, title of its group or "")."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    try:
        props = json.loads(m.group(1))["props"]["pageProps"]
        links = props.get("links") or props["account"]["links"]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise SystemExit("Cette page n’est pas un Linktree lisible")
    groups = {str(l.get("id")): l.get("title") or "" for l in links if l.get("type") == "GROUP"}
    out = []
    for l in links:
        parent = l.get("parent")
        parent = parent.get("id") if isinstance(parent, dict) else parent  # a number here, a text there
        if l.get("type") != "GROUP" and l.get("url") and l.get("title"):
            out.append((l["title"].strip(), l["url"].strip(), groups.get(str(parent), "")))
    return out


def items(links, site, today):
    """What to put on the wall for each link: (kind, data, address of the PDF to copy or None)."""
    out = []
    for title, url, group in links:
        u = urllib.parse.urlsplit(url)
        if (u.hostname or "").removeprefix("www.") == site.removeprefix("www."):
            continue
        if len(title) > 100:  # the name of a web page, as its site wrote it: "Title - Title - Site"
            title = title.split(" - ")[0]
        data = {"title": cut(title, 140), "date": "", "url": url, "source": "", "body": "", "net": "",
                "group": "", "file": "", "level": LINK}
        if u.path.lower().endswith(".pdf"):
            name, day = dated(data["title"], today)
            kind = "cr" if MINUTES.search(title + " " + group) else "article"
            out.append((kind, dict(data, title=cut(name, 140), date=day, url="", group=group_name(group) if group else "",
                                   level=PDF), url))
        else:
            insta = (u.hostname or "").removeprefix("www.") == "instagram.com"
            out.append(("lien", dict(data, net="insta" if insta else ""), None))
    return out


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) import_linktree"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def post(url, token, body):
    """Send JSON, or a PDF as it is. Answers (status, what the site said)."""
    raw = isinstance(body, bytes)
    req = urllib.request.Request(url, data=body if raw else json.dumps(body).encode(), headers={
        "Content-Type": "application/pdf" if raw else "application/json", "Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}


def run(linktree, admin_link, fetch=fetch, today=None, log=print):
    m = re.fullmatch(r"(https?://[^/#?]+)/([a-z0-9][a-z0-9-]*)/?#(?:com|admin)=([\w-]{10,})", admin_link.strip())
    if not m:
        raise SystemExit("Lien illisible : il ressemble à https://univpop.fr/jussieu#com=…")
    base, uni, token = m.groups()
    api = f"{base}/api/u/{uni}"
    if not re.match(r"https?://", linktree):
        linktree = "https://linktr.ee/" + linktree.lstrip("@/")
    todo = items(read(fetch(linktree).decode("utf-8", "replace")), urllib.parse.urlsplit(base).hostname,
                 today or datetime.date.today().isoformat())
    added = there = failed = 0
    for kind, data, pdf in todo:
        if pdf:
            try:
                status, answer = post(api + "/files", token, fetch(pdf))
            except OSError as e:
                status, answer = 0, {"error": str(e)}
            if status != 200:
                log(f"  PDF non copié ({answer.get('error', status)}) : {data['title']} reste un lien vers {pdf}")
                data, failed = dict(data, url=pdf), failed + 1
            else:
                data = dict(data, file=answer["file"])
        status, answer = post(api + "/items", token, {"kind": kind, "data": data})
        if status == 200:
            added += 1
            log(f"+ {data['title']}" + (f" ({data['group']})" if data["group"] else ""))
        elif status == 409:
            there += 1
        else:
            failed += 1
            log(f"  Non ajouté ({answer.get('error', status)}) : {data['title']}")
            if status in (403, 404):  # the link is not a com's, or the university is not there: the rest would fail too
                raise SystemExit("Arrêt : ce lien ne permet pas d’écrire sur cette page (il faut le lien d’un·e com)")
    log(f"{added} ajoutés, {there} déjà là, {failed} à revoir")
    return added, there, failed


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sys.exit(1 if run(sys.argv[1], sys.argv[2])[2] else 0)
