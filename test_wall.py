"""Tests for the wall (what admins post) in server.py. Run:  python3 -m unittest -v   (from this folder)

Each test starts a real server on a free port with an empty temporary database
and talks to it over HTTP, exactly as the page does.
"""
import http.client
import json
import hashlib
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
import urllib.parse

import server

server.KEEP_CONTACT = 10 ** 5  # the classes of these tests have fixed days: no contact grows old while they run

CR = {"title": "AG du 12 novembre", "date": "2026-11-12", "url": "", "source": "",
      "body": "# Ordre du jour\nPremier point.\n\nDeuxième point.", "net": ""}
ARTICLE = {"title": "Un article", "date": "2026-11-10", "url": "https://example.org/article",
           "source": "Le journal", "body": "", "net": ""}
LIEN = {"title": "Le compte Instagram", "date": "", "url": "https://www.instagram.com/jussieu.mobilisee/",
        "source": "", "body": "", "net": "insta"}
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
CLASS = {"title": "Lecture collective", "date": "2026-11-13", "start": "14:00", "end": "16:00",
         "place": "Amphi", "room": "Amphi 1", "host": "Camille", "contact": "", "notes": ""}


class Base(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        os.unlink(self.path)
        self.app = server.App(self.path)
        self.owner = self.app.new_owner_key
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for ext in ("", "-wal", "-shm", "-journal"):
            if os.path.exists(self.path + ext):
                os.unlink(self.path + ext)
        shutil.rmtree(self.app.files, ignore_errors=True)

    def call(self, method, path, body=None, token=None, raw=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if token:
            h["Authorization"] = "Bearer " + token
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            h["Content-Type"] = "application/json"
        try:
            conn.request(method, path, body=data, headers=h)
            r = conn.getresponse()
            payload = r.read()
            self.headers = dict(r.getheaders())
        finally:
            conn.close()
        try:
            return r.status, json.loads(payload)
        except ValueError:
            return r.status, payload

    # shortcuts
    def first_admin(self, uni="jussieu", label="Ada"):
        s, j = self.call("POST", f"/api/owner/unis/{uni}/name", {"label": label, "role": "com"}, self.owner)  # the wall is the coms'
        self.assertEqual(s, 200, j)
        return j["token"]

    def add(self, token, kind="cr", data=CR, uni="jussieu", want=200):
        s, j = self.call("POST", f"/api/u/{uni}/items", {"kind": kind, "data": data}, token)
        self.assertEqual(s, want, j)
        return j

    def new_uni(self, body):
        """A university is opened by an update, on the command line (--new-uni): this is what it runs."""
        try:
            return 200, self.app.tx(lambda c: self.app.new_uni(c, body.get("name", ""), body.get("places", [])))
        except server.Err as e:
            return e.status, {"error": e.msg}

    def state(self, token=None, uni="jussieu"):
        s, j = self.call("GET", f"/api/u/{uni}/wall", token=token)
        self.assertEqual(s, 200, j)
        return j

    def full(self, iid, token=None, uni="jussieu"):
        s, j = self.call("GET", f"/api/u/{uni}/items/{iid}", token=token)
        self.assertEqual(s, 200, j)
        return j

    def candidate(self, token, label="Grace"):
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": label}, token)
        self.assertEqual(s, 200, j)
        s, k = self.call("POST", "/api/u/jussieu/join", {"code": j["code"]})  # the candidate types their number
        self.assertEqual(s, 200, k)
        return dict(j, token=k["token"])


class Reading(Base):
    def test_a_new_site_has_jussieu_and_an_empty_page(self):
        self.assertTrue(self.owner)
        s, j = self.call("GET", "/api/unis")
        self.assertEqual((s, j), (200, [{"id": "jussieu", "name": "Jussieu"}]))
        st = self.state()
        self.assertEqual(st["uni"], {"id": "jussieu", "name": "Jussieu"})
        self.assertEqual(st["items"], [])
        self.assertIsNone(st["admin"])
        self.assertNotIn("admins", st)

    def test_the_owner_link_is_only_known_once(self):
        self.assertIsNone(server.App(self.path).new_owner_key)
        again = server.App(self.path, reset_owner=True).new_owner_key
        self.assertTrue(again and again != self.owner)
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[0], 403)
        self.assertEqual(self.call("GET", "/api/owner", token=again)[0], 200)

    def test_unknown_university(self):
        self.assertEqual(self.call("GET", "/api/u/nowhere/wall")[0], 404)
        self.assertEqual(self.call("GET", "/api/u/nowhere/items/1")[0], 404)

    def test_everyone_reads_everything_without_a_link(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        self.add(t, "article", ARTICLE)
        self.add(t, "lien", LIEN)
        st = self.state()
        self.assertEqual([i["kind"] for i in st["items"]], ["cr", "article", "lien"])
        self.assertEqual(self.full(n)["body"], CR["body"])
        self.assertNotIn("by", self.full(n))  # who saved it is for admins
        self.assertEqual(self.full(n, t)["by"], "Ada")

    def test_the_lists_carry_the_first_words_not_the_whole_text(self):
        t = self.first_admin()
        self.add(t, data=dict(CR, body="# Titre\n" + "mot " * 5000))
        self.add(t, "article", ARTICLE)
        long, short = self.state()["items"]
        self.assertNotIn("body", long)
        self.assertTrue(long["text"])
        self.assertTrue(long["excerpt"].startswith("mot mot"))  # the heading is left out
        self.assertLessEqual(len(long["excerpt"]), 240)
        self.assertFalse(short["text"])  # only a link: the page sends people straight there
        self.assertEqual(short["excerpt"], "")

    def test_a_text_is_found_only_under_its_own_university(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        self.new_uni({"name": "Nanterre"})
        self.assertEqual(self.call("GET", f"/api/u/nanterre/items/{n}")[0], 404)
        self.assertEqual(self.call("GET", "/api/u/jussieu/items/999")[0], 404)


class Writing(Base):
    def test_only_admins_can_add_change_or_delete(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        ts = self.full(n)["ts"]
        for token in (None, "not-a-real-link", self.owner):
            self.add(token, want=403)
            self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}",
                                       {"data": dict(CR, title="Piraté"), "ts": ts}, token)[0], 403)
            self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}/delete", {}, token)[0], 403)
        self.assertEqual(self.full(n)["title"], CR["title"])
        self.assertEqual(len(self.state()["items"]), 1)

    def test_an_admin_link_works_for_its_university_only(self):
        t = self.first_admin()
        self.new_uni({"name": "Nanterre"})
        other = self.first_admin("nanterre", "Bob")
        self.add(t, uni="nanterre", want=403)
        n = self.add(other, uni="nanterre")["id"]
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}/delete", {}, t)[0], 404)
        self.assertEqual(self.call("POST", f"/api/u/nanterre/items/{n}/delete", {}, t)[0], 403)
        self.assertEqual(len(self.state(uni="nanterre")["items"]), 1)
        self.assertIsNone(self.state(t, "nanterre")["admin"])
        self.add(t, uni="nowhere", want=404)

    def test_add_a_compte_rendu_an_article_and_a_link(self):
        t = self.first_admin()
        a = self.add(t)["id"]
        b = self.add(t, "article", ARTICLE)["id"]
        c = self.add(t, "lien", LIEN)["id"]
        self.assertEqual({k: v for k, v in self.full(a).items() if k in CR}, CR)
        self.assertEqual(self.full(b)["source"], "Le journal")
        self.assertEqual(self.full(c)["net"], "insta")
        self.assertEqual(self.full(c)["kind"], "lien")

    def test_what_is_refused(self):
        t = self.first_admin()
        bad = [
            ("cr", dict(CR, title="  ")),                       # no title
            ("cr", dict(CR, date="12/11/2026")),                # not a date
            ("cr", dict(CR, date="2026-02-30")),                # not a day that exists
            ("cr", dict(CR, body="", url="")),                  # nothing to read
            ("article", dict(ARTICLE, url="javascript:alert(1)")),
            ("article", dict(ARTICLE, url="https://exa mple.org")),
            ("article", dict(ARTICLE, url="https://user:pw@example.org")),
            ("article", dict(ARTICLE, url="pas une adresse")),
            ("lien", dict(LIEN, url="")),                       # a link needs an address
            ("lien", dict(LIEN, net="tiktok")),                 # unknown kind of link
            ("cr", dict(CR, title="x" * 141)),
            ("cr", dict(CR, body="x" * 50001)),
            ("cr", dict(CR, title=12)),
            ("tract", CR),                                      # unknown kind
            ("cr", "pas un objet"),
            (None, CR),
        ]
        for kind, data in bad:
            with self.subTest(kind=kind, data=str(data)[:60]):
                self.add(t, kind, data, want=400)
        self.assertEqual(self.state()["items"], [])

    def test_addresses_are_tidied(self):
        t = self.first_admin()
        cases = [("example.org/page", "", "https://example.org/page"),          # https:// left out
                 ("@jussieu.mobilisee", "insta", "https://www.instagram.com/jussieu.mobilisee/"),
                 ("jussieu_mob", "insta", "https://www.instagram.com/jussieu_mob/"),
                 ("https://www.instagram.com/autre/", "insta", "https://www.instagram.com/autre/"),
                 ("http://example.org/a?b=1&c=2", "", "http://example.org/a?b=1&c=2")]
        for i, (typed, net, stored) in enumerate(cases):
            n = self.add(t, "lien", dict(LIEN, title=f"Lien {i}", url=typed, net=net))["id"]
            self.assertEqual(self.full(n)["url"], stored)

    def test_fields_of_the_wrong_kind_are_dropped(self):
        t = self.first_admin()
        n = self.add(t, "lien", dict(LIEN, date="2026-11-12", body="texte"))["id"]
        self.assertEqual((self.full(n)["date"], self.full(n)["body"]), ("", ""))
        n = self.add(t, "cr", dict(CR, net="insta", extra="x"))["id"]
        self.assertEqual(self.full(n)["net"], "")
        self.assertNotIn("extra", self.full(n))

    def test_the_same_thing_twice_is_refused(self):
        t = self.first_admin()
        self.add(t)
        self.add(t, want=409)
        self.assertEqual(len(self.state()["items"]), 1)

    def test_change(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        ts = self.full(n)["ts"]
        s, j = self.call("POST", f"/api/u/jussieu/items/{n}", {"data": dict(CR, title="AG du 12"), "ts": ts}, t)
        self.assertEqual(s, 200, j)
        self.assertGreater(j["ts"], ts)
        self.assertEqual(self.full(n)["title"], "AG du 12")
        self.assertEqual(self.full(n)["kind"], "cr")
        # nothing changed
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}",
                                   {"data": dict(CR, title="AG du 12"), "ts": j["ts"]}, t)[0], 400)
        # invalid
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}",
                                   {"data": dict(CR, title=""), "ts": j["ts"]}, t)[0], 400)
        self.assertEqual(self.call("POST", "/api/u/jussieu/items/999", {"data": CR, "ts": 1}, t)[0], 404)

    def test_two_admins_changing_the_same_text_do_not_overwrite_each_other(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        ts = self.full(n)["ts"]
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}",
                                   {"data": dict(CR, body="Version A"), "ts": ts}, t)[0], 200)
        s, j = self.call("POST", f"/api/u/jussieu/items/{n}", {"data": dict(CR, body="Version B"), "ts": ts}, t)
        self.assertEqual(s, 409, j)  # opened before A was saved
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}", {"data": dict(CR, body="Version B")}, t)[0], 409)
        self.assertEqual(self.full(n)["body"], "Version A")

    def test_delete_and_numbers_are_never_given_twice(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}/delete", {}, t)[0], 200)
        self.assertEqual(self.call("GET", f"/api/u/jussieu/items/{n}")[0], 404)
        self.assertEqual(self.call("POST", f"/api/u/jussieu/items/{n}/delete", {}, t)[0], 404)
        self.assertEqual(self.state()["items"], [])
        self.assertGreater(self.add(t)["id"], n)  # an old shared address never shows a newer text

    def test_a_long_text_fits_and_a_huge_message_does_not(self):
        t = self.first_admin()
        n = self.add(t, data=dict(CR, body="é" * 50000))["id"]
        self.assertEqual(len(self.full(n)["body"]), 50000)
        try:
            s, j = self.call("POST", "/api/u/jussieu/items", token=t, raw=b"x" * (server.MAX_POST + 1))
        except (BrokenPipeError, ConnectionResetError):
            return  # refused on its size alone, before it was all sent: the line is cut, which says no as well
        self.assertEqual(s, 413, j)

    def test_unreadable_messages(self):
        t = self.first_admin()
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", token=t, raw=b"{pas du json")[0], 400)
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", token=t, raw=b"[1,2]")[0], 400)

    def test_line_endings_are_made_the_same(self):
        t = self.first_admin()
        n = self.add(t, data=dict(CR, body="un\r\ndeux\rtrois"))["id"]
        self.assertEqual(self.full(n)["body"], "un\ndeux\ntrois")


class Admins(Base):
    def test_the_owner_names_the_first_coms_then_steps_back(self):
        t = self.first_admin()
        self.assertEqual(self.state(t)["admin"], {"id": 1, "label": "Ada", "role": "com"})
        for i in range(server.OWNER_NAMES - 1):
            self.first_admin(label=f"Com {i}")
        s, j = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Eve", "role": "com"}, self.owner)
        self.assertEqual(s, 409, j)
        self.assertEqual(self.call("POST", "/api/owner/unis/jussieu/first-admin", {"label": "Eve"}, "wrong")[0], 403)
        self.assertEqual(self.call("POST", "/api/owner/unis/jussieu/first-admin", {"label": ""}, self.owner)[0], 400)
        self.assertEqual(self.call("POST", "/api/owner/unis/nowhere/first-admin", {"label": "Eve"}, self.owner)[0], 404)

    def test_admin_links_are_stored_as_fingerprints_only(self):
        t = self.first_admin()
        c = sqlite3.connect(self.path)
        stored = [r[0] for r in c.execute("SELECT token FROM admins")] + [r[0] for r in c.execute("SELECT v FROM meta")]
        c.close()
        self.assertNotIn(t, stored)
        self.assertNotIn(self.owner, stored)
        self.assertIn(server.sha(t), stored)

    def test_one_admin_alone_is_a_majority(self):
        t = self.first_admin()
        j = self.candidate(t)
        self.assertEqual(j["status"], "passed")
        self.assertEqual(self.state(j["token"])["admin"]["label"], "Grace")

    def test_two_admins_must_both_agree(self):
        a = self.first_admin()
        b = self.candidate(a)["token"]
        j = self.candidate(a, "Linus")
        self.assertEqual(j["status"], "open")
        self.assertIsNone(self.state(j["token"])["admin"])  # the link does not work yet
        self.add(j["token"], want=403)
        s, v = self.call("POST", f"/api/u/jussieu/motions/{j['id']}/vote", {"yes": True}, b)
        self.assertEqual((s, v["status"]), (200, "passed"))
        self.assertEqual(self.state(j["token"])["admin"]["label"], "Linus")

    def test_a_refused_candidate_never_gets_in(self):
        a = self.first_admin()
        b = self.candidate(a)["token"]
        j = self.candidate(a, "Mallory")
        s, v = self.call("POST", f"/api/u/jussieu/motions/{j['id']}/vote", {"yes": False}, b)
        self.assertEqual((s, v["status"]), (200, "rejected"))
        self.assertIsNone(self.state(j["token"])["admin"])
        self.assertEqual(self.call("POST", f"/api/u/jussieu/motions/{j['id']}/vote", {"yes": True}, b)[0], 409)

    def test_revoking_kills_the_link(self):
        coms = [self.first_admin()] + [self.first_admin(label=f"Com {i}") for i in range(2, 8)]  # seven: one may go
        a, b, c = coms[:3]
        target = self.state(c)["admin"]["id"]
        s, m = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": target}, a)
        self.assertEqual((s, m["status"]), (200, "open"))  # 1 of 7 is not a majority
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": target}, b)[0], 409)
        for t in coms[3:6]:
            self.call("POST", f"/api/u/jussieu/motions/{m['id']}/vote", {"yes": True}, t)
        self.assertIsNone(self.state(c)["admin"])
        self.add(c, want=403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": 999}, a)[0], 404)

    def test_the_admin_screen_is_for_admins(self):
        a = self.first_admin()
        self.candidate(a)
        st = self.state(a)
        self.assertEqual([x["label"] for x in st["admins"]], ["Ada", "Grace"])
        self.assertEqual(st["motions"][0]["status"], "passed")
        self.assertNotIn("motions", self.state())
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "X"})[0], 403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions/1/vote", {"yes": True})[0], 403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "coup"}, a)[0], 400)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions/1/vote", {"yes": "oui"}, a)[0], 400)


class Owner(Base):
    def test_add_a_university(self):
        s, j = self.new_uni({"name": "Paris 8 Saint-Denis"})
        self.assertEqual((s, j), (200, {"id": "paris-8-saint-denis"}))
        self.assertEqual(self.new_uni({"name": "Paris 8 Saint-Denis"})[0], 409)
        self.assertEqual(self.new_uni({"name": "API"})[0], 400)
        self.assertEqual(self.new_uni({"name": "!!!"})[0], 400)
        self.assertEqual(self.call("POST", "/api/owner/unis", {"name": "Lyon 2"}, self.owner)[0], 404)  # not from the site
        s, j = self.call("GET", "/api/owner", token=self.owner)
        self.assertEqual([u["id"] for u in j["unis"]], ["jussieu", "paris-8-saint-denis"])
        self.assertEqual(self.state(uni="paris-8-saint-denis")["items"], [])


class Pages(Base):
    def test_with_one_university_the_address_opens_it(self):
        s, _ = self.call("GET", "/")
        self.assertEqual((s, self.headers["Location"]), (302, "/jussieu"))
        self.new_uni({"name": "Nanterre"})
        s, page = self.call("GET", "/")
        self.assertEqual(s, 200)
        self.assertIn(b"<!doctype html>", page)

    def test_the_page_is_served_for_a_university_and_for_one_text(self):
        for path in ("/jussieu", "/jussieu/", "/jussieu/12", "/nanterre", "/jussieu/calendrier", "/jussieu/calendrier/"):
            s, page = self.call("GET", path)
            self.assertEqual(s, 200, path)
            self.assertIn(b"Univpop", page)
            self.assertEqual(b'id="q" type="search" value=' in page, "calendrier" not in path, path)  # the wall's search field
            self.assertIn("frame-ancestors 'none'", self.headers["Content-Security-Policy"])
            self.assertEqual(self.headers["Referrer-Policy"], "no-referrer")

    def test_everything_else_is_unknown(self):
        for path in ("/jussieu/abc", "/jussieu/12/34", "/jussieu/calendrier/12", "/jussieu/Calendrier", "/Jussieu", "/server.py", "/../server.py", "/fonts/../server.py",
                     "/fonts/nope.woff2", "/api/nope"):
            self.assertEqual(self.call("GET", path)[0], 404, path)
        self.assertEqual(self.call("POST", "/jussieu", {})[0], 404)
        self.assertEqual(self.call("GET", "/api/u/jussieu/items")[0], 404)

    def test_fonts(self):
        s, data = self.call("GET", "/fonts/anton-400.woff2")
        self.assertEqual(s, 200)
        self.assertEqual(data[:4], b"wOF2")
        self.assertIn("immutable", self.headers["Cache-Control"])

    def test_every_font_and_address_the_page_asks_for_exists(self):
        import re
        for name in ("index.html", "calendrier.html"):
            page = (server.HERE / name).read_text(encoding="utf-8")
            fonts = set(re.findall(r"url\((/fonts/[^)]+)\)", page))
            self.assertTrue(fonts)
            for f in fonts:
                self.assertEqual(self.call("GET", f)[0], 200, f)
            self.assertNotRegex(page, r"(src|href)=[\"']https?://")  # nothing is loaded from another site
            # the addresses written in full in the page (those with a number in them are tried elsewhere)
            asked = set(re.findall(r"(?:api\('(GET|POST)',|act\()[`'](/[^`'?$]*(?:\$\{UNI\}[^`'?$]*)?)[`'?]", page))
            self.assertGreater(len(asked), 5, name)
            for verb, path in asked:                         # act(…) always posts
                path = "/api" + path.replace("${UNI}", "jussieu")
                self.assertNotEqual(self.call(verb or "POST", path, None if verb == "GET" else {})[0], 404, path)


class Announcements(Base):
    def test_an_announcement_needs_only_its_message(self):
        t = self.first_admin()
        n = self.add(t, "annonce", {"title": "Prochaine AG jeudi 12 h 30"})["id"]
        item = self.state()["items"][0]
        self.assertEqual((item["kind"], item["title"], item["date"], item["text"]), ("annonce", "Prochaine AG jeudi 12 h 30", "", False))
        self.assertEqual((self.full(n)["kind"], self.full(n)["body"]), ("annonce", ""))

    def test_its_details_open_like_a_text(self):
        t = self.first_admin()
        body = "Amphi 25.\n" + "détail " * 80
        n = self.add(t, "annonce", {"title": "AG", "body": body, "date": "2026-11-20", "url": "example.org/odj",
                                    "source": "ignoré", "net": "insta"})["id"]
        item = self.state()["items"][0]
        self.assertNotIn("body", item)                 # the page gets the first words, like for any text
        self.assertEqual((item["text"], item["excerpt"]), (True, " ".join(body.split())[:240]))
        self.assertEqual(self.full(n)["body"], body.strip())
        self.assertEqual((item["date"], item["url"], item["source"], item["net"]), ("2026-11-20", "https://example.org/odj", "", ""))

    def test_what_is_refused(self):
        t = self.first_admin()
        self.add(t, "annonce", {"title": ""}, want=400)
        self.add(t, "annonce", {"title": "AG", "date": "jeudi"}, want=400)
        self.add(t, "annonce", {"title": "AG", "body": "x" * 601}, want=400)
        self.add(t, "annonce", {"title": "AG", "url": "javascript:alert(1)"}, want=400)
        self.add(None, "annonce", {"title": "AG"}, want=403)


class Importance(Base):
    def test_a_number_from_0_to_5_and_2_when_none_is_chosen(self):
        t = self.first_admin()
        a = self.add(t)["id"]
        b = self.add(t, "lien", dict(LIEN, level=5))["id"]
        c = self.add(t, "article", dict(ARTICLE, level=0))["id"]
        levels = {i["id"]: i["level"] for i in self.state()["items"]}
        self.assertEqual(levels, {a: 2, b: 5, c: 0})
        self.assertEqual(self.call("GET", f"/api/u/jussieu/items/{b}")[1]["level"], 5)

    def test_anything_else_is_refused(self):
        t = self.first_admin()
        for bad in (6, -1, 2.5, "3", None, True, [1]):
            s, j = self.call("POST", "/api/u/jussieu/items", {"kind": "cr", "data": dict(CR, level=bad)}, t)
            self.assertEqual((s, j["error"]), (400, "Importance invalide"), bad)
        self.assertEqual(self.state()["items"], [])

    def test_changing_only_the_number_is_a_change(self):
        t = self.first_admin()
        r = self.add(t)
        s, j = self.call("POST", f"/api/u/jussieu/items/{r['id']}", {"data": dict(CR, level=4), "ts": r["ts"]}, t)
        self.assertEqual(s, 200, j)
        self.assertEqual(self.state()["items"][0]["level"], 4)
        s, j = self.call("POST", f"/api/u/jussieu/items/{r['id']}", {"data": dict(CR, level=4), "ts": j["ts"]}, t)
        self.assertEqual(s, 400, j)                    # nothing changed

    def test_what_was_saved_before_the_numbers_existed_reads_as_2(self):
        t = self.first_admin()
        i = self.add(t)["id"]
        c = sqlite3.connect(self.path)
        d = json.loads(c.execute("SELECT data FROM items WHERE id=?", (i,)).fetchone()[0])
        del d["level"]
        c.execute("UPDATE items SET data=? WHERE id=?", (json.dumps(d), i))
        c.commit()
        c.close()
        self.assertEqual(self.state()["items"][0]["level"], 2)
        self.assertEqual(self.call("GET", f"/api/u/jussieu/items/{i}")[1]["level"], 2)


class Search(Base):
    def find(self, q, uni="jussieu", want=200):
        s, j = self.call("GET", f"/api/u/{uni}/search?q=" + urllib.parse.quote(q))
        self.assertEqual(s, want, j)
        return j.get("hits")

    def setUp(self):
        super().setUp()
        t = self.t = self.first_admin()
        self.cr = str(self.add(t, "cr", dict(CR, body="# Finances\n" + "blabla " * 30 + "La caisse de grève a reçu 300 €. " + "suite " * 60))["id"])
        self.art = str(self.add(t, "article", ARTICLE)["id"])
        self.lien = str(self.add(t, "lien", dict(LIEN, title="Caisse de grève", url="https://example.org/caisse", net=""))["id"])

    def test_words_are_looked_for_in_titles_sources_addresses_and_texts(self):
        self.assertEqual(set(self.find("caisse")), {self.cr, self.lien})
        self.assertEqual(set(self.find("journal")), {self.art})           # the source
        self.assertEqual(set(self.find("example.org/article")), {self.art})  # the address
        self.assertEqual(self.find("introuvable"), {})

    def test_capitals_and_accents_do_not_matter(self):
        for q in ("GREVE", "grève", "Gréve", "  caisse   de GREVE "):
            self.assertEqual(set(self.find(q)), {self.cr, self.lien}, q)

    def test_every_word_must_be_there(self):
        self.assertEqual(set(self.find("caisse 300")), {self.cr})
        self.assertEqual(set(self.find("AG caisse")), {self.cr})          # one in the title, one in the text
        self.assertEqual(self.find("caisse introuvable"), {})

    def test_a_find_in_a_text_comes_with_the_words_around_it(self):
        hits = self.find("300")
        self.assertIn("La caisse de grève a reçu 300 €.", hits[self.cr])
        self.assertTrue(hits[self.cr].startswith("… ") and hits[self.cr].endswith(" …"))
        self.assertLess(len(hits[self.cr]), 160)
        self.assertNotIn("#", self.find("finances")[self.cr])             # the heading sign is not shown
        self.assertEqual(self.find("caisse")[self.lien], "")              # found in the name: nothing to quote

    def test_too_little_or_too_much(self):
        self.assertEqual(self.find(""), {})
        self.assertEqual(self.find("a"), {})                               # one letter would find everything
        self.assertEqual(set(self.find("ag")), {self.cr})
        self.find("x" * 81, want=400)

    def test_only_what_is_on_the_page_of_that_university(self):
        self.new_uni({"name": "Nanterre"})
        t2 = self.first_admin("nanterre")
        self.add(t2, "cr", dict(CR, title="Caisse à Nanterre"), uni="nanterre")
        self.assertEqual(set(self.find("caisse")), {self.cr, self.lien})
        self.assertEqual(len(self.find("caisse", uni="nanterre")), 1)
        self.find("caisse", uni="nowhere", want=404)
        self.call("POST", f"/api/u/jussieu/items/{self.lien}/delete", {}, self.t)
        self.assertEqual(set(self.find("caisse")), {self.cr})             # not what is in the trash

    def test_a_text_typed_with_separate_accents_is_found_too(self):
        n = str(self.add(self.t, "cr", dict(CR, title="Autre", body="Une re\u0301union de\u0301cisive."))["id"])
        self.assertEqual(set(self.find("réunion")), {n})
        self.assertEqual(self.find("décisive")[n], "Une réunion décisive.")


class Trash(Base):
    def setUp(self):
        super().setUp()
        self.t = self.first_admin()
        self.n = self.add(self.t)["id"]

    def post(self, path, body=None, token="admin"):
        return self.call("POST", f"/api/u/jussieu/{path}", body or {}, self.t if token == "admin" else token)

    def edit(self, **changes):
        s, j = self.post(f"items/{self.n}", {"data": dict(CR, **changes), "ts": self.full(self.n)["ts"]})
        self.assertEqual(s, 200, j)

    def age(self, sql, days):
        c = sqlite3.connect(self.path)
        c.execute(sql, (server.now() - days * 86400000,))
        c.commit()
        c.close()

    def test_a_deleted_text_leaves_the_page_and_waits_in_the_trash(self):
        self.assertEqual(self.post(f"items/{self.n}/delete")[0], 200)
        self.assertEqual(self.state()["items"], [])
        self.assertEqual(self.call("GET", f"/api/u/jussieu/items/{self.n}")[0], 404)
        self.assertEqual(self.call("GET", f"/api/u/jussieu/items/{self.n}", token=self.t)[0], 404)
        trash = self.state(self.t)["trash"]
        self.assertEqual([(x["id"], x["kind"], x["title"]) for x in trash], [(self.n, "cr", CR["title"])])
        self.assertEqual(self.state(self.t)["items"], [])
        # in the trash it can no longer be changed or deleted again
        self.assertEqual(self.post(f"items/{self.n}", {"data": dict(CR, title="X"), "ts": 1})[0], 404)
        self.assertEqual(self.post(f"items/{self.n}/delete")[0], 404)

    def test_readers_never_see_the_trash_or_the_journal(self):
        self.post(f"items/{self.n}/delete")
        st = self.state()
        self.assertNotIn("trash", st)
        self.assertNotIn("log", st)
        self.assertNotIn(CR["title"], json.dumps(st, ensure_ascii=False))

    def test_restore_puts_it_back_as_it_was(self):
        before = self.full(self.n)
        self.post(f"items/{self.n}/delete")
        self.assertEqual(self.post(f"items/{self.n}/restore")[0], 200)
        self.assertEqual(self.full(self.n), before)  # same number, same text
        self.assertEqual(self.state(self.t)["trash"], [])
        self.assertEqual(self.post(f"items/{self.n}/restore")[0], 404)  # not in the trash any more
        self.assertEqual(self.post("items/999/restore")[0], 404)

    def test_gone_for_good_only_from_the_trash_and_it_leaves_no_trace(self):
        self.edit(title="Titre changé")
        self.assertEqual(self.post(f"items/{self.n}/purge")[0], 404)  # still online: delete it first
        self.post(f"items/{self.n}/delete")
        self.assertEqual(self.post(f"items/{self.n}/purge")[0], 200)
        st = self.state(self.t)
        self.assertEqual(st["trash"], [])
        self.assertEqual([x["what"] for x in st["log"]], ["purge", "del", "edit", "add"])
        self.assertEqual({x["title"] for x in st["log"]}, {""})  # its titles are gone from the journal
        self.assertFalse(any(x["undo"] for x in st["log"]))      # and so is the older version
        c = sqlite3.connect(self.path)
        everything = json.dumps([list(r) for r in c.execute("SELECT * FROM items")] + [list(r) for r in c.execute("SELECT * FROM log")],
                                ensure_ascii=False)
        c.close()
        self.assertNotIn("Premier point", everything)
        self.assertNotIn(CR["title"], everything)
        self.assertEqual(self.post(f"items/{self.n}/restore")[0], 404)
        self.assertGreater(self.add(self.t)["id"], self.n)  # its number is not given again

    def test_the_trash_empties_itself_after_30_days(self):
        self.post(f"items/{self.n}/delete")
        self.age("UPDATE items SET gone=?", server.TRASH_DAYS - 1)
        self.assertEqual(len(self.state(self.t)["trash"]), 1)
        self.age("UPDATE items SET gone=?", server.TRASH_DAYS + 1)
        self.assertEqual(self.state(self.t)["trash"], [])
        self.assertEqual(self.post(f"items/{self.n}/restore")[0], 404)

    def test_the_same_thing_can_be_added_again_while_the_first_is_in_the_trash(self):
        self.post(f"items/{self.n}/delete")
        self.add(self.t)
        self.assertEqual(len(self.state()["items"]), 1)

    def test_only_admins_of_that_university(self):
        self.post(f"items/{self.n}/delete")
        self.new_uni({"name": "Nanterre"})
        other = self.first_admin("nanterre", "Bob")
        for token in (None, "wrong", self.owner, other):
            self.assertEqual(self.post(f"items/{self.n}/restore", token=token)[0], 403)
            self.assertEqual(self.post(f"items/{self.n}/purge", token=token)[0], 403)
            self.assertEqual(self.post("log/1/revert", token=token)[0], 403)
        self.assertEqual(self.call("POST", f"/api/u/nanterre/items/{self.n}/restore", {}, other)[0], 404)
        self.assertEqual(len(self.state(self.t)["trash"]), 1)

    def test_the_journal_says_who_did_what(self):
        b = self.candidate(self.t)["token"]
        self.edit(title="AG du 12")
        self.call("POST", f"/api/u/jussieu/items/{self.n}/delete", {}, b)
        self.call("POST", f"/api/u/jussieu/items/{self.n}/restore", {}, b)
        log = self.state(self.t)["log"]
        self.assertEqual([(x["what"], x["by"], x["title"], x["item"], x["kind"]) for x in log], [
            ("restore", "Grace", "AG du 12", self.n, "cr"), ("del", "Grace", "AG du 12", self.n, "cr"),
            ("edit", "Ada", "AG du 12", self.n, "cr"), ("add", "Ada", CR["title"], self.n, "cr")])
        self.assertEqual([x["undo"] for x in log], [False, False, True, False])  # only a change can be undone

    def test_undo_a_change(self):
        original = self.full(self.n)
        self.edit(title="Saccagé", body="Tout effacé")
        entry = self.state(self.t)["log"][0]["id"]
        s, j = self.post(f"log/{entry}/revert")
        self.assertEqual(s, 200, j)
        now = self.full(self.n)
        self.assertEqual((now["title"], now["body"]), (original["title"], original["body"]))
        self.assertGreater(now["ts"], original["ts"])  # an open form elsewhere is now out of date
        self.assertEqual(self.post(f"log/{entry}/revert")[0], 400)  # already as it was before that change
        # the undo is itself a change in the journal, and can be undone
        redo = self.state(self.t)["log"][0]
        self.assertEqual((redo["what"], redo["undo"]), ("edit", True))
        self.assertEqual(self.post(f"log/{redo['id']}/revert")[0], 200)
        self.assertEqual(self.full(self.n)["title"], "Saccagé")

    def test_what_cannot_be_undone(self):
        self.edit(title="Changé")
        log = self.state(self.t)["log"]
        self.assertEqual(self.post(f"log/{log[1]['id']}/revert")[0], 404)  # an addition
        self.assertEqual(self.post("log/999/revert")[0], 404)
        self.post(f"items/{self.n}/delete")
        self.assertEqual(self.post(f"log/{log[0]['id']}/revert")[0], 409)  # in the trash: put it back first
        self.post(f"items/{self.n}/restore")
        self.age("UPDATE log SET ts=?", server.TRASH_DAYS + 1)
        self.assertFalse(any(x["undo"] for x in self.state(self.t)["log"]))  # older versions are kept 30 days
        self.assertEqual(self.post(f"log/{log[0]['id']}/revert")[0], 404)

    def test_the_journal_keeps_its_last_lines(self):
        keep, server.LOG_KEEP = server.LOG_KEEP, 3
        try:
            for i in range(5):
                self.edit(title=f"Version {i}")
            self.assertEqual([x["title"] for x in self.state(self.t)["log"]], ["Version 4", "Version 3", "Version 2"])
        finally:
            server.LOG_KEEP = keep

class OneSite(Base):
    """The wall and the calendar are one site: the same universities, the same admins, one database."""

    def state_cal(self, token=None, uni="jussieu"):
        s, j = self.call("GET", f"/api/u/{uni}/state", token=token)
        self.assertEqual(s, 200, j)
        return j

    def cal_admin(self, label="Zoé"):
        s, j = self.call("POST", "/api/owner/unis/jussieu/name", {"label": label, "role": "admin"}, self.owner)
        self.assertEqual(s, 200, j)
        return j["token"]

    def test_a_com_link_is_for_the_wall_and_an_admin_link_for_the_calendar(self):
        com, adm = self.first_admin(), self.cal_admin()
        self.add(com)
        self.add(adm, want=403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/rooms", {"op": "add", "rooms": ["Atrium 1"]}, com)[0], 403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/rooms", {"op": "add", "rooms": ["Atrium 1"]}, adm)[0], 200)
        self.assertEqual(self.state(token=com)["admin"]["role"], "com")
        self.assertEqual(self.state(token=adm)["admin"]["role"], "admin")  # an admin sees the journal of the wall
        self.assertEqual(self.state_cal(adm)["admin"]["label"], "Zoé")
        self.assertIsNone(self.state_cal(com)["admin"])
        self.assertEqual(self.state_cal(adm)["uni"]["rooms"], ["Atrium 1"])

    def test_both_pages_show_the_same_members_and_votes(self):
        com, adm = self.first_admin(), self.cal_admin()
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "Bob"}, adm)  # alone: passes at once
        self.assertEqual((s, j["status"]), (200, "passed"))
        bob = self.call("POST", "/api/u/jussieu/join", {"code": j["code"]})[1]["token"]
        self.assertEqual(self.call("POST", "/api/u/jussieu/rooms", {"op": "add", "rooms": ["Atrium 1"]}, bob)[0], 200)
        people = lambda st: [(a["label"], a["role"]) for a in st["admins"]]
        self.assertEqual(people(self.state(token=com)), people(self.state_cal(bob)))
        self.assertEqual(people(self.state(token=com)), [("Ada", "com"), ("Zoé", "admin"), ("Bob", "admin")])
        self.assertEqual(self.state(token=com)["motions"], self.state_cal(bob)["motions"][:1] and [
            dict(m, mine=None) for m in self.state_cal(adm)["motions"]])

    def test_a_class_and_a_post_live_side_by_side(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        s, j = self.call("POST", "/api/u/jussieu/proposals", {"kind": "add", "data": dict(CLASS, date="2099-01-02"), "name": ""}, self.cal_admin())
        self.assertEqual(s, 200, j)
        self.assertEqual([c["title"] for c in self.state_cal()["classes"]], [CLASS["title"]])
        self.assertEqual([i["id"] for i in self.state()["items"]], [n])
        self.assertNotIn("items", self.state_cal())      # the calendar gets its own half only
        self.assertEqual(sorted(self.state()["classes"][0]),  # the wall gets the next classes, in short
                         ["date", "id", "place", "room", "start", "tbc", "title", "type"])

    def test_a_new_university_has_its_places_an_empty_wall_and_an_empty_calendar(self):
        s, j = self.new_uni({"name": "Nanterre", "places": ["Bât. A", "Pelouse"]})
        self.assertEqual((s, j), (200, {"id": "nanterre"}))
        self.assertEqual(self.state(uni="nanterre")["items"], [])
        cal = self.state_cal(uni="nanterre")
        self.assertEqual((cal["uni"]["places"], cal["classes"]), (["Bât. A", "Pelouse"], []))
        for name in ("Fonts", "API", "Static"):          # addresses the site itself uses
            self.assertEqual(self.new_uni({"name": name})[0], 400, name)

    def test_only_a_text_of_the_wall_may_be_long(self):
        t = self.first_admin()
        long = {"kind": "cr", "data": dict(CR, body="é" * 30000)}
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", long, t)[0], 200)
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals", raw=b" " * 20001)[0], 413)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", raw=b" " * 20001, token=t)[0], 413)

    def test_a_calendar_from_before_the_wall_gets_one(self):
        """univpop.fr was the calendar alone: its database opens as it is, and gains the wall."""
        t = self.cal_admin("Ada")
        self.call("POST", "/api/u/jussieu/proposals", {"kind": "add", "data": CLASS, "name": ""}, t)
        c = sqlite3.connect(self.path)
        c.executescript("DROP TABLE items; DROP TABLE log;")  # what the calendar's database had: everything but these
        c.close()
        app = server.App(self.path)
        self.assertIsNone(app.new_owner_key)                # the owner link is still the same
        cal = app.tx(lambda c: app.state(c, "jussieu", t))
        self.assertEqual(([x["title"] for x in cal["classes"]], cal["admin"]["label"]), ([CLASS["title"]], "Ada"))
        self.assertEqual(app.tx(lambda c: app.wall(c, "jussieu", t))["items"], [])
        with self.assertRaises(server.Err):  # the admins of the calendar stay admins: they post nothing
            app.tx(lambda c: app.save(c, "jussieu", {"kind": "cr", "data": CR}, t))
        com = app.tx(lambda c: app.owner_name(c, "jussieu", {"label": "Cy", "role": "com"}, self.owner))["token"]
        n = app.tx(lambda c: app.save(c, "jussieu", {"kind": "cr", "data": CR}, com))["id"]  # the first com, typed in by the owner
        self.assertEqual([i["id"] for i in app.tx(lambda c: app.wall(c, "jussieu", ""))["items"]], [n])


class QR(Base):
    def rows(self, text):
        return ["".join(map(str, row)) for row in server.qr(text)]

    def test_the_right_size_and_the_three_corner_squares(self):
        g = self.rows("https://mobpop.fr/jussieu")
        self.assertEqual((len(g), {len(r) for r in g}), (25, {25}))
        self.assertEqual(set("".join(g)), {"0", "1"})
        square = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
        self.assertEqual([r[:7] for r in g[:7]], square)
        self.assertEqual([r[-7:] for r in g[:7]], square)
        self.assertEqual([r[:7] for r in g[-7:]], square)
        self.assertEqual(g[6][8:17], "101010101")  # the dotted line between the squares

    def test_known_codes(self):
        # each of these was compared, bit for bit, with the python-qrcode library and read back with the zxing decoder
        import hashlib
        known = {"https://mobpop.fr/jussieu": (25, "d33307bc49960dd4b61e98fc53f78437b2a5df9a867ab02c7cc6cb763d5d88ca"),
                 "https://mobpop.fr/universite-paris-8-vincennes-saint-denis/123456":
                     (37, "05e745e2a5a78a2d9dda17433fb3688a3507703479b9b0cfe54d0536ec9530db"),
                 "https://example.org/" + "abcdefghij" * 18: (57, "2fc1dd151e70111084b727f45adc1ea199e41e8b021f05c17fa6e3ffaaea3891")}
        for text, (size, digest) in known.items():
            g = self.rows(text)
            self.assertEqual(len(g), size)
            self.assertEqual(hashlib.sha256("\n".join(g).encode()).hexdigest(), digest, text)

    def test_the_size_grows_with_the_text(self):
        sizes = [len(server.qr("x" * n)) for n in (1, 14, 15, 26, 27, 122, 123, 213)]
        self.assertEqual(sizes, [21, 21, 25, 25, 29, 45, 49, 57])
        with self.assertRaises(server.Err):
            server.qr("x" * 214)
        self.assertEqual(len(server.qr("é" * 7)), 21)   # 14 bytes
        self.assertEqual(len(server.qr("é" * 8)), 25)   # 16 bytes: counted in bytes, not letters

    def test_over_http(self):
        s, j = self.call("GET", "/api/qr?t=https%3A%2F%2Fmobpop.fr%2Fjussieu")
        self.assertEqual(s, 200, j)
        self.assertEqual(j["rows"], self.rows("https://mobpop.fr/jussieu"))
        self.assertEqual(self.call("GET", "/api/qr")[0], 400)
        self.assertEqual(self.call("GET", "/api/qr?t=")[0], 400)
        self.assertEqual(self.call("GET", "/api/qr?t=" + "x" * 214)[0], 400)


class Previews(Base):
    """What a chat app shows when an address is shared: it reads the page's head and nothing else."""

    def page(self, path):
        s, body = self.call("GET", path)
        self.assertEqual(s, 200, path)
        return body.decode()

    def test_the_university_page(self):
        p = self.page("/jussieu")
        self.assertIn("<title>Univpop · Jussieu</title>", p)
        self.assertIn('<meta property="og:title" content="Univpop · Jussieu">', p)
        self.assertIn("<title>Univpop · Jussieu</title>", self.page("/jussieu?cr"))
        self.assertIn("<title>Univpop · Jussieu</title>", self.page("/jussieu?qr"))
        self.assertIn("<title>Univpop</title>", self.page("/nowhere"))

    def test_search_engines_may_list_what_leads_somewhere(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        self.new_uni({"name": "Nanterre"})  # two universities: / is the home
        off = '<meta name="robots" content="noindex">'
        for path in ("/", "/jussieu", "/jussieu?liste", "/jussieu?cr", f"/jussieu/{n}", "/jussieu/calendrier"):
            self.assertNotIn("noindex", self.page(path), path)
        for path in ("/nowhere", "/nowhere/calendrier", "/nowhere/3", f"/jussieu/{n + 1}", "/jussieu?qr"):
            self.assertIn(off, self.page(path), path)
        only_a_link = self.add(t, "article", ARTICLE)["id"]  # nothing to read here: the wall sends people straight out
        self.assertIn(off, self.page(f"/jussieu/{only_a_link}"))
        self.call("POST", f"/api/u/jussieu/items/{n}/delete", {}, t)
        self.assertIn(off, self.page(f"/jussieu/{n}"))    # in the trash: engines drop it
        for name in ("index.html", "calendrier.html"):       # nothing in the files themselves keeps engines away
            self.assertNotIn("noindex", (server.HERE / name).read_text(encoding="utf-8"))

    def test_what_the_pages_fetch_is_readable_but_not_listed(self):
        for path in ("/api/u/jussieu/wall", "/api/u/jussieu/state", "/api/unis", "/api/nope"):
            self.call("GET", path)
            self.assertEqual(self.headers.get("X-Robots-Tag"), "noindex", path)
        self.call("GET", "/jussieu")
        self.assertNotIn("X-Robots-Tag", self.headers)
        s, body = self.call("GET", "/robots.txt")  # the wall may be read; the classes may not (the owner's choice)
        self.assertEqual((s, body), (200, b"User-agent: *\nDisallow: /api/u/*/state\n"))

    def test_the_headers_alone_can_be_asked_for(self):
        for path in ("/jussieu", "/jussieu/calendrier", "/api/u/jussieu/wall"):
            s, body = self.call("GET", path)
            want = (s, self.headers["Content-Type"], self.headers["Content-Length"])
            s, head = self.call("HEAD", path)
            self.assertEqual((s, self.headers["Content-Type"], self.headers["Content-Length"]), want, path)
            self.assertEqual(head, b"", path)
        self.assertEqual(self.call("HEAD", "/api/nope")[0], 404)

    def test_the_calendar(self):
        p = self.page("/jussieu/calendrier")
        self.assertIn("<title>Calendrier · Jussieu</title>", p)
        self.assertIn('<meta property="og:description" content="Jussieu : les cours, jour par jour.">', p)
        self.assertIn("<title>Univpop</title>", self.page("/nowhere/calendrier"))

    def test_one_text(self):
        t = self.first_admin()
        n = self.add(t)["id"]
        p = self.page(f"/jussieu/{n}")
        self.assertIn(f"<title>{CR['title']} · Univpop Jussieu</title>", p)
        self.assertIn('<meta property="og:description" content="Premier point. Deuxième point.">', p)
        self.call("POST", f"/api/u/jussieu/items/{n}/delete", {}, t)
        p = self.page(f"/jussieu/{n}")  # in the trash: nothing of it is shown
        self.assertIn("<title>Univpop · Jussieu</title>", p)
        self.assertNotIn(CR["title"], p)

    def test_a_title_cannot_break_out_of_the_page(self):
        t = self.first_admin()
        evil = '"><script>alert(1)</script>'
        n = self.add(t, data=dict(CR, title=evil, body=evil + " suite"))["id"]
        p = self.page(f"/jussieu/{n}")
        self.assertNotIn("<script>alert(1)", p)
        self.assertIn("&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt; · Univpop Jussieu</title>", p)

    def test_the_state_carries_the_server_time(self):
        self.assertAlmostEqual(self.state()["now"], server.now(), delta=5000)


class Pdfs(Base):
    def setUp(self):
        super().setUp()
        self.t = self.first_admin()

    def send(self, data=PDF, token=None, want=200, uni="jussieu"):
        s, j = self.call("POST", f"/api/u/{uni}/files", raw=data, token=self.t if token is None else token)
        self.assertEqual(s, want, j)
        return j.get("file")

    def cr(self, h, want=200, kind="cr", **more):
        return self.add(self.t, kind, dict(CR, body="", file=h, **more), want=want)

    def on_disk(self, h):
        return os.path.isfile(self.app.pdf_path(h))

    def rows(self, sql, *args):
        c = sqlite3.connect(self.path)
        try:
            out = c.execute(sql, args).fetchall()
            c.commit()
            return out
        finally:
            c.close()

    def act(self, what, iid=1, want=200):
        s, j = self.call("POST", f"/api/u/jussieu/items/{iid}/{what}", {}, self.t)
        self.assertEqual(s, want, j)

    def test_an_admin_attaches_a_pdf_and_everyone_opens_it(self):
        h = self.send()
        self.assertEqual(h, hashlib.sha256(PDF).hexdigest())
        self.assertTrue(self.on_disk(h))
        self.cr(h)                                          # no text, no link: the PDF is enough
        self.assertEqual(self.state()["items"][0]["file"], h)
        self.assertEqual(self.full(1)["file"], h)
        s, data = self.call("GET", "/jussieu/1.pdf")
        self.assertEqual((s, data), (200, PDF))
        self.assertEqual(self.headers["Content-Type"], "application/pdf")
        self.assertEqual(self.headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Content-Security-Policy", self.headers)   # the page's rules would stop the browser's PDF reader
        self.assertNotIn("X-Robots-Tag", self.headers)              # engines may list it
        self.assertIn("inline; filename=\"jussieu-1.pdf\"; filename*=UTF-8''AG%20du%2012%20novembre.pdf",
                      self.headers["Content-Disposition"])
        tag = self.headers["ETag"]
        s, data = self.call("GET", "/jussieu/1.pdf", headers={"If-None-Match": tag})   # the browser has it already
        self.assertEqual((s, data), (304, b""))
        s, data = self.call("HEAD", "/jussieu/1.pdf")
        self.assertEqual((s, data, self.headers["Content-Length"]), (200, b"", str(len(PDF))))

    def test_only_admins_send_and_only_pdfs(self):
        self.send(token="", want=403)
        self.send(token="x" * 30, want=403)
        self.new_uni({"name": "Nanterre"})
        self.send(token=self.first_admin("nanterre"), want=403)   # an admin of another university
        self.send(uni="nowhere", want=404)
        self.send(b"<html>%PDF-", want=400)
        self.send(b"", want=400)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM files"), [(0,)])
        self.assertFalse(os.path.exists(self.app.files))

    def test_a_pdf_has_a_size_limit_and_a_university_has_room_for_so_many(self):
        one, all_ = server.FILE_MAX, server.FILES_MAX
        try:
            server.FILE_MAX = len(PDF)
            self.send()
            self.send(PDF + b"\n", want=413)
            self.send(PDF + b"\n", token="", want=403)       # a stranger is told so before the size is looked at
            server.FILE_MAX, server.FILES_MAX = one, 2 * len(PDF) + 1
            self.send(PDF + b"1")
            self.send(PDF + b"22", want=413)                 # no room left
            self.send()                                      # one that is there already takes none
        finally:
            server.FILE_MAX, server.FILES_MAX = one, all_

    def test_what_can_have_a_pdf(self):
        h = self.send()
        self.add(self.t, "cr", dict(CR, body=""), want=400)           # a text, a link or a PDF
        self.cr("0" * 64, want=400)                                    # never sent
        self.cr(h.upper(), want=400)
        self.cr("../" + h, want=400)
        self.cr(h, kind="article")
        self.add(self.t, "annonce", {"title": "Tract de jeudi", "date": "", "url": "", "source": "", "body": "", "net": "", "file": h})
        self.add(self.t, "lien", dict(LIEN, file=h))                   # a link is a link
        self.assertEqual([i["file"] for i in self.state()["items"]], [h, h, ""])
        for path, want in (("/jussieu/1.pdf", 200), ("/jussieu/2.pdf", 200), ("/jussieu/3.pdf", 404), ("/jussieu/9.pdf", 404),
                           ("/nowhere/1.pdf", 404), ("/jussieu/1.PDF", 404), ("/jussieu/calendrier.pdf", 404)):
            self.assertEqual(self.call("GET", path)[0], want, path)
        self.assertEqual(self.call("POST", "/jussieu/1.pdf", {})[0], 404)

    def test_the_pdf_follows_what_it_belongs_to(self):
        h = self.send()
        self.cr(h)
        self.act("delete")
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[0], 404)   # in the trash: nobody opens it
        self.assertTrue(self.on_disk(h))
        self.act("restore")
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[0], 200)
        self.act("delete")
        self.act("purge")                                              # gone for good, at once
        self.assertFalse(self.on_disk(h))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM files"), [(0,)])
        self.cr(h, want=400)                                           # it has to be sent again
        self.cr(self.send())

    def test_a_pdf_two_things_hold_stays_until_the_last_is_gone(self):
        h = self.send()
        self.cr(h)
        self.cr(h, title="Le même, autrement")
        self.act("delete", 1)
        self.act("purge", 1)
        self.assertTrue(self.on_disk(h))
        self.assertEqual(self.call("GET", "/jussieu/2.pdf")[0], 200)
        self.act("delete", 2)
        self.act("purge", 2)
        self.assertFalse(self.on_disk(h))

    def test_a_replaced_pdf_is_kept_as_long_as_the_change_can_be_undone(self):
        old, new = self.send(), self.send(PDF + b"v2")
        ts = self.cr(old)["ts"]
        s, j = self.call("POST", "/api/u/jussieu/items/1", {"data": dict(CR, body="", file=new), "ts": ts}, self.t)
        self.assertEqual(s, 200, j)
        s, data = self.call("GET", "/jussieu/1.pdf")
        self.assertEqual(data, PDF + b"v2")                            # the same address, the new PDF
        self.assertEqual(self.headers["ETag"], f'"{new}"')
        self.assertTrue(self.on_disk(old))
        log = [l for l in self.state(self.t)["log"] if l["undo"]][0]
        self.assertEqual(self.call("POST", f"/api/u/jussieu/log/{log['id']}/revert", {}, self.t)[0], 200)
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[1], PDF)
        # 30 days later the version before is dropped, and its PDF with it
        self.rows("UPDATE log SET ts=ts-? WHERE was IS NOT NULL", (server.TRASH_DAYS + 1) * 86400000)
        self.rows("UPDATE files SET ts=ts-?", 2 * server.FILE_WAIT)
        self.state(self.t)
        self.assertEqual((self.on_disk(old), self.on_disk(new)), (True, False))
        self.act("delete")
        self.act("purge")
        self.assertFalse(self.on_disk(old))

    def test_purging_takes_the_pdfs_of_the_older_versions_too(self):
        old, new = self.send(), self.send(PDF + b"v2")
        ts = self.cr(old)["ts"]
        self.call("POST", "/api/u/jussieu/items/1", {"data": dict(CR, body="", file=new), "ts": ts}, self.t)
        self.act("delete")
        self.act("purge")
        self.assertEqual((self.on_disk(old), self.on_disk(new)), (False, False))

    def test_a_pdf_that_was_sent_and_never_saved_waits_a_day(self):
        lost = self.send()
        kept = self.send(PDF + b"kept")
        self.cr(kept)
        self.send(PDF + b"other")                                      # nothing is dropped the same day
        self.assertTrue(self.on_disk(lost))
        self.rows("UPDATE files SET ts=ts-?", server.FILE_WAIT + 1000)
        self.send(PDF + b"another")
        self.assertEqual((self.on_disk(lost), self.on_disk(kept)), (False, True))
        s, j = self.call("POST", "/api/u/jussieu/items", {"kind": "cr", "data": dict(CR, body="", file=lost)}, self.t)
        self.assertEqual((s, j["error"]), (400, "Ce PDF n’est plus là : ajoutez-le de nouveau"))

    def test_two_universities_with_the_same_pdf(self):
        self.new_uni({"name": "Nanterre"})
        n = self.first_admin("nanterre")
        h = self.send()
        self.assertEqual(self.send(token=n, uni="nanterre"), h)
        self.cr(h)
        self.add(n, "cr", dict(CR, body="", file=h), uni="nanterre")
        self.act("delete")
        self.act("purge")
        self.assertTrue(self.on_disk(h))                               # Nanterre still has it
        self.assertEqual(self.call("GET", "/nanterre/2.pdf")[0], 200)
        self.assertEqual(self.call("GET", "/jussieu/2.pdf")[0], 404)
        self.cr(h, want=400)                                           # and Jussieu no longer does

    def test_a_pdf_lost_from_the_disk_is_unknown_until_it_is_sent_again(self):
        h = self.send()
        self.cr(h)
        os.unlink(self.app.pdf_path(h))
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[0], 404)
        self.send()
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[1], PDF)

    def test_nothing_is_taken_off_the_disk_when_the_change_fails(self):
        h = self.send()
        self.cr(h)
        self.act("delete")

        def fails(c):
            self.app.purge(c, "jussieu", 1, self.t)
            raise RuntimeError
        with self.assertRaises(RuntimeError):
            self.app.tx(fails)
        self.assertTrue(self.on_disk(h))
        self.act("restore")
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[0], 200)

    def test_backups_take_the_pdfs_along(self):
        h, other = self.send(), self.send(PDF + b"never saved")
        self.cr(h)
        with tempfile.TemporaryDirectory() as folder:
            first = server.backup(self.path, folder)
            self.assertEqual(sorted(os.listdir(os.path.join(folder, "pdf"))), sorted([h + ".pdf", other + ".pdf"]))
            with open(os.path.join(folder, "pdf", h + ".pdf"), "rb") as f:
                self.assertEqual(f.read(), PDF)
            os.rename(first, os.path.join(folder, "calendrier-20000101-000000.sqlite"))   # as if it had been taken long ago
            self.act("delete")
            self.act("purge")
            server.backup(self.path, folder)                           # the older copy still points to it
            self.assertIn(h + ".pdf", os.listdir(os.path.join(folder, "pdf")))
            server.backup(self.path, folder, keep=1)                   # the older copy is dropped: so is the PDF only it had
            self.assertEqual(os.listdir(os.path.join(folder, "pdf")), [other + ".pdf"])


class Groups(Base):
    def setUp(self):
        super().setUp()
        self.t = self.first_admin()

    def test_a_compte_rendu_and_an_article_can_be_in_a_group(self):
        self.add(self.t, "cr", dict(CR, group="  AG étudiantes "))
        self.add(self.t, "article", dict(ARTICLE, group="Presse"))
        self.add(self.t, "cr", CR | {"title": "Sans groupe"})
        self.assertEqual([i["group"] for i in self.state()["items"]], ["AG étudiantes", "Presse", ""])
        self.assertEqual(self.full(1)["group"], "AG étudiantes")
        self.add(self.t, "cr", dict(CR, title="Trop long", group="x" * 41), want=400)
        self.add(self.t, "cr", dict(CR, title="Pas un texte", group=3), want=400)

    def test_links_and_announcements_have_none(self):
        self.add(self.t, "lien", dict(LIEN, group="Réseaux"))
        self.add(self.t, "annonce", {"title": "Demain", "date": "", "url": "", "source": "", "body": "", "net": "", "group": "Urgent"})
        self.assertEqual([i["group"] for i in self.state()["items"]], ["", ""])

    def test_the_search_finds_a_group_by_its_name(self):
        self.add(self.t, "cr", dict(CR, group="AG du personnel"))
        self.add(self.t, "cr", dict(CR, title="Autre"))
        s, j = self.call("GET", "/api/u/jussieu/search?q=personnel")
        self.assertEqual(list(j["hits"]), ["1"])

    def test_what_was_saved_before_groups_and_pdfs(self):
        c = sqlite3.connect(self.path)
        old = {k: v for k, v in CR.items()}                            # no level, no group, no file
        c.execute("INSERT INTO items(uni,kind,data,ts,author) VALUES('jussieu','cr',?,1,1)", (json.dumps(old),))
        c.commit()
        c.close()
        i = self.state()["items"][0]
        self.assertEqual((i["group"], i["file"], i["level"]), ("", "", server.LEVEL))
        self.assertEqual(self.full(1)["file"], "")
        self.assertEqual(self.call("GET", "/jussieu/1.pdf")[0], 404)
        same = dict(CR, group="", file="", level=server.LEVEL)
        s, j = self.call("POST", "/api/u/jussieu/items/1", {"data": same, "ts": 1}, self.t)
        self.assertEqual((s, j["error"]), (400, "Rien n’a changé"))
        s, j = self.call("POST", "/api/u/jussieu/items/1", {"data": dict(same, group="AG étudiantes"), "ts": 1}, self.t)
        self.assertEqual(s, 200, j)
        self.assertEqual(self.call("GET", "/api/u/jussieu/search?q=ordre")[0], 200)


class Backup(Base):
    def test_backup_keeps_the_newest_copies(self):
        t = self.first_admin()
        self.add(t)
        with tempfile.TemporaryDirectory() as folder:
            out = server.backup(self.path, folder)
            c = sqlite3.connect(out)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)
            c.close()
            for i in range(4):
                open(os.path.join(folder, f"calendrier-2000010{i}-000000.sqlite"), "w").close()
            server.backup(self.path, folder, keep=2)
            self.assertEqual(len(os.listdir(folder)), 2)


if __name__ == "__main__":
    unittest.main()


class ClassesOnTheWall(Base):
    """The wall is sent the next classes of the calendar, which it shows in green among its blocks."""

    def put(self, data):
        if not hasattr(self, "zoe"):
            s, j = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Zoé", "role": "admin"}, self.owner)
            self.assertEqual(s, 200, j)
            self.zoe = j["token"]
        return self.call("POST", "/api/u/jussieu/proposals", {"kind": "add", "data": data, "name": ""}, self.zoe)

    def test_the_next_classes_come_with_the_wall_without_contact_or_notes(self):
        far, gone = "2099-01-02", "2000-01-02"
        for date, title in ((far, "Demain"), (gone, "Autrefois")):
            s, j = self.put(data=dict(CLASS, date=date, title=title, contact="a@b.org", notes="secret"))
            self.assertEqual(s, 200, j)
        got = self.state()["classes"]
        self.assertEqual([c["title"] for c in got], ["Demain"])  # what is over is not sent
        self.assertEqual(sorted(got[0]), ["date", "id", "place", "room", "start", "tbc", "title", "type"])

    def test_no_more_than_thirty_and_the_soonest_first(self):
        for k in range(32):
            self.put(data=dict(CLASS, date=f"2099-02-{k % 28 + 1:02d}", title=f"Cours {k}"))
        got = self.state()["classes"]
        self.assertEqual(len(got), 30)
        self.assertEqual([c["date"] for c in got], sorted(c["date"] for c in got))
