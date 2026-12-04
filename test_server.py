"""Tests for the calendar in server.py (the wall: test_wall.py). Run:  python3 -m unittest -v   (from this folder)

Each test starts a real server on a free port with an empty temporary database
and talks to it over HTTP, exactly as the page does.
"""
import http.client
import json
import os
import sqlite3
import tempfile
import threading
import unittest

import server

server.KEEP_CONTACT = 10 ** 5  # the classes of these tests have fixed days: no contact grows old while they run

CLASS = {"title": "Lecture collective", "date": "2026-11-13", "start": "14:00", "end": "16:00",
         "place": "Amphi", "room": "Amphi 1", "host": "@camille", "contact": "", "notes": ""}


class Base(unittest.TestCase):
    RATE = dict(rate_max=1000, rate_window=600, rate_gap=0)  # no throttling unless a test asks for it

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        os.unlink(self.path)
        self.app = server.App(self.path, **self.RATE)
        self.owner = self.app.new_owner_key
        self.keepers = {}  # see put
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for ext in ("", "-wal", "-shm", "-journal"):
            if os.path.exists(self.path + ext):
                os.unlink(self.path + ext)

    def call(self, method, path, body=None, token=None, raw=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if token:
            h["Authorization"] = "Bearer " + token
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            h["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        payload = r.read()
        conn.close()
        try:
            return r.status, json.loads(payload)
        except ValueError:
            return r.status, payload

    # shortcuts
    def first_admin(self, uni="jussieu", label="Ada"):
        s, j = self.call("POST", f"/api/owner/unis/{uni}/first-admin", {"label": label}, self.owner)
        self.assertEqual(s, 200, j)
        return j["token"]

    def name(self, role, label, uni="jussieu", want=200):
        """The owner types in one of the first admins or coms; returns their link token."""
        s, j = self.call("POST", f"/api/owner/unis/{uni}/name", {"label": label, "role": role}, self.owner)
        self.assertEqual(s, want, j)
        return j.get("token")

    def wall(self, token=None, uni="jussieu"):
        s, j = self.call("GET", f"/api/u/{uni}/wall", token=token)
        self.assertEqual(s, 200, j)
        return j

    def new_uni(self, body):
        """A university is opened by an update, on the command line (--new-uni): this is what it runs."""
        try:
            return 200, self.app.tx(lambda c: self.app.new_uni(c, body.get("name", ""), body.get("places", [])))
        except server.Err as e:
            return e.status, {"error": e.msg}

    def propose(self, uni="jussieu", token=None, **over):
        body = {"kind": "add", "data": dict(CLASS), "name": "@moi"}
        body.update(over)
        return self.call("POST", f"/api/u/{uni}/proposals", body, token)

    def put(self, uni="jussieu", **over):
        """A change made by an admin of that university (Zoé, named for that): it is in the calendar at once."""
        if uni not in self.keepers:
            self.keepers[uni] = self.first_admin(uni, "Zoé")
        return self.propose(uni, self.keepers[uni], **over)

    def state(self, uni="jussieu", token=None):
        s, j = self.call("GET", f"/api/u/{uni}/state", token=token)
        self.assertEqual(s, 200, j)
        return j

    def add_admin(self, by, label, uni="jussieu"):
        """An admin puts a candidate to the vote; returns (motion id, status, candidate's link token)."""
        s, j = self.call("POST", f"/api/u/{uni}/motions", {"kind": "add", "label": label}, by)
        self.assertEqual(s, 200, j)
        self.assertNotIn("token", j)  # whoever proposes never holds the link
        return j["id"], j["status"], self.join(j["code"], uni)

    def join(self, code, uni="jussieu", want=200):
        """The candidate types the number they were sent; returns their link token."""
        s, j = self.call("POST", f"/api/u/{uni}/join", {"code": code})
        self.assertEqual(s, want, j)
        return j.get("token")

    def vote(self, by, motion, yes, uni="jussieu"):
        return self.call("POST", f"/api/u/{uni}/motions/{motion}/vote", {"yes": yes}, by)

    def is_admin(self, token, uni="jussieu"):
        return self.state(uni, token)["admin"] is not None


class Pages(Base):
    def test_page_is_served_for_a_university(self):
        for path in ("/jussieu/calendrier", "/jussieu/calendrier/"):
            s, body = self.call("GET", path)
            self.assertEqual(s, 200)
            self.assertIn(b"<!doctype html>", body)
            self.assertIn(b'id="nav"', body)
            self.assertIn(b"/proposals", body)             # the calendar's page, not the wall's

    def test_entry_goes_straight_to_the_only_university(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/")
        r = conn.getresponse()
        r.read()
        self.assertEqual((r.status, r.getheader("Location")), (302, "/jussieu"))
        conn.close()
        self.new_uni({"name": "Nanterre"})
        s, body = self.call("GET", "/")  # two universities: the page lets people choose
        self.assertEqual(s, 200)
        self.assertIn(b"<!doctype html>", body)

    def test_fonts_come_from_this_server_only(self):
        for name in ("anton-400", "barlow-semi-condensed-400", "barlow-semi-condensed-500",
                     "barlow-semi-condensed-600", "barlow-semi-condensed-700"):
            s, body = self.call("GET", f"/fonts/{name}.woff2")
            self.assertEqual((s, body[:4]), (200, b"wOF2"), name)
            self.assertIn(f"/fonts/{name}.woff2".encode(), self.call("GET", "/jussieu/calendrier")[1])
        self.assertEqual(self.call("GET", "/fonts/../server.py")[0], 404)
        self.assertEqual(self.call("GET", "/fonts/missing.woff2")[0], 404)
        for p in ("/icon.png", "/apple-touch-icon.png"):  # the logo a phone puts on its home screen
            s, body = self.call("GET", p)
            self.assertEqual((s, body[:4]), (200, b"\x89PNG"), p)
        self.assertIn(b'rel="apple-touch-icon" href="/icon.png"', self.call("GET", "/jussieu")[1])
        page = self.call("GET", "/jussieu/calendrier")[1]
        self.assertNotIn(b"googleapis", page)
        self.assertNotIn(b"gstatic", page)
        self.assertNotIn(b"http://", page.replace(b"http://www.w3.org", b""))
        self.assertNotIn(b"https://", page)

    def test_the_note_of_the_last_update_and_its_pictures(self):
        s, m = self.call("GET", "/maj/maj.json")
        self.assertEqual((s, bool(m["id"]), bool(m["title"]), bool(m["items"])), (200, True, True, True))
        for x in m["items"]:
            self.assertTrue(x["t"] and x["l"], x)
            for f, alt in x["img"]:  # every picture it names is there, and described
                s, body = self.call("GET", f"/maj/{f}")
                self.assertEqual((s, body[:2], bool(alt)), (200, b"\xff\xd8", True), f)
        s, n = self.call("GET", "/maj/annonce.json")  # the piece of news for everyone: empty, or an id and a text
        self.assertEqual(s, 200)
        self.assertTrue(not n or n["id"] and n["text"], n)
        for bad in ("/maj/../server.py", "/maj/missing.jpg", "/maj/maj.txt"):
            self.assertEqual(self.call("GET", bad)[0], 404, bad)
        self.assertEqual(self.new_uni({"name": "Maj"})[0], 400)  # that address is taken

    def test_import_adds_valid_classes_only(self):
        n = self.app.tx(lambda c: self.app.import_classes(c, "jussieu", [dict(CLASS), dict(CLASS, title="Deux")]))
        self.assertEqual((n, len(self.state()["classes"])), (2, 2))
        with self.assertRaises(server.Err):
            self.app.tx(lambda c: self.app.import_classes(c, "jussieu", [dict(CLASS, title="Trois"), dict(CLASS, date="hier")]))
        self.assertEqual(len(self.state()["classes"]), 2)  # one bad row cancels the whole file
        with self.assertRaises(server.Err):
            self.app.tx(lambda c: self.app.import_classes(c, "nowhere", [dict(CLASS)]))

    def test_unknown_addresses(self):
        self.assertEqual(self.call("GET", "/a/b/c")[0], 404)
        self.assertEqual(self.call("GET", "/api/nothing")[0], 404)
        self.assertEqual(self.call("GET", "/api/u/nowhere/state")[0], 404)

    def test_starts_with_jussieu_and_its_three_places(self):
        self.assertEqual(self.call("GET", "/api/unis")[1], [{"id": "jussieu", "name": "Jussieu"}])
        st = self.state()
        self.assertEqual(st["uni"]["places"], ["Atrium", "Amphi", "À travers les barreaux"])
        self.assertEqual((st["classes"], st["proposals"], st["admin"]), ([], [], None))


class Owner(Base):
    def test_owner_link_is_required(self):
        self.assertEqual(self.call("GET", "/api/owner")[0], 403)
        self.assertEqual(self.call("GET", "/api/owner", token="wrong")[0], 403)
        self.assertEqual(self.call("POST", "/api/owner/unis/jussieu/first-admin", {"label": "X"}, "wrong")[0], 403)
        for token in ("wrong", self.owner):  # nobody opens a university from the site: an update does (--new-uni)
            self.assertEqual(self.call("POST", "/api/owner/unis", {"name": "Nanterre"}, token)[0], 404)
        self.assertEqual([u["id"] for u in self.call("GET", "/api/unis")[1]], ["jussieu"])
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[0], 200)

    def test_the_owner_types_in_as_many_admins_and_coms_as_were_named(self):
        for role in ("admin", "com"):
            for i in range(14):  # no most
                self.assertEqual(self.name(role, f"{role} {i}", want=200) is not None, True)
        left = self.call("GET", "/api/owner", token=self.owner)[1]["unis"][0]
        self.assertEqual((left["admins"], left["coms"], left["left"]), (14, 14, {"const": 6}))
        self.assertEqual(self.call("POST", "/api/owner/unis/jussieu/name", {"label": "X", "role": "king"}, self.owner)[0], 400)

    def test_owner_link_is_not_an_admin_link(self):
        self.assertFalse(self.is_admin(self.owner))

    def test_first_admin_needs_a_name(self):
        self.assertEqual(self.call("POST", "/api/owner/unis/jussieu/first-admin", {"label": " "}, self.owner)[0], 400)

    def test_owner_adds_a_university(self):
        s, j = self.new_uni({"name": "Nanterre Université", "places": ["Hall", " "]})
        self.assertEqual((s, j), (200, {"id": "nanterre-universite"}))
        self.assertEqual(self.state("nanterre-universite")["uni"]["places"], ["Hall"])
        self.assertEqual(self.new_uni({"name": "Nanterre Université"})[0], 409)
        self.assertEqual(self.new_uni({"name": "!!!"})[0], 400)

    def test_owner_key_survives_a_restart_and_can_be_replaced(self):
        again = server.App(self.path, **self.RATE)
        self.assertIsNone(again.new_owner_key)  # not shown a second time
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[0], 200)
        replaced = server.App(self.path, reset_owner=True, **self.RATE)
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[0], 403)
        self.assertEqual(self.call("GET", "/api/owner", token=replaced.new_owner_key)[0], 200)

    def test_links_are_stored_hashed(self):
        ada = self.first_admin()
        with open(self.path, "rb") as f:
            blob = f.read()
        self.assertNotIn(ada.encode(), blob)
        self.assertNotIn(self.owner.encode(), blob)


class Proposals(Base):
    def test_anyone_proposes_and_gets_numbers_in_order(self):
        self.assertEqual(self.propose()[1]["n"], 1)
        self.assertEqual(self.propose(data=dict(CLASS, title="Autre cours"))[1]["n"], 2)
        st = self.state()
        self.assertEqual([p["n"] for p in st["proposals"]], [1, 2])
        self.assertEqual(st["proposals"][0]["status"], "p")
        self.assertEqual(st["classes"], [])  # nothing is in the calendar before an admin accepts

    def test_same_waiting_proposal_gives_the_same_number(self):
        self.assertEqual(self.propose()[1], {"n": 1, "fresh": True, "applied": False})
        self.assertEqual(self.propose()[1], {"n": 1, "fresh": False})
        self.assertEqual(len(self.state()["proposals"]), 1)

    def test_invalid_proposals_are_refused(self):
        bad = [
            dict(CLASS, title="  "), dict(CLASS, date="2026-02-30"), dict(CLASS, date="13/11/2026"),
            dict(CLASS, start="25:00"), dict(CLASS, start=""), dict(CLASS, end="13:00"), dict(CLASS, end="14:00"),
            dict(CLASS, title="x" * 241), dict(CLASS, notes="x" * 601), dict(CLASS, room=12), "texte", None,
        ]
        for data in bad:
            s, j = self.propose(data=data)
            self.assertEqual(s, 400, (data, j))
        self.assertEqual(self.propose(kind="hack")[0], 400)
        self.assertEqual(self.propose(name="x" * 61)[0], 400)
        self.assertEqual(self.state()["proposals"], [])

    def test_unknown_fields_are_dropped_and_text_is_trimmed(self):
        self.propose(data=dict(CLASS, title="  Lecture  ", evil="<script>"))
        data = self.state()["proposals"][0]["data"]
        self.assertEqual(data["title"], "Lecture")
        self.assertNotIn("evil", data)

    def test_end_time_is_optional(self):
        self.assertEqual(self.propose(data=dict(CLASS, end=""))[0], 200)

    def test_the_contact_must_be_a_way_to_reach_someone(self):
        for bad in ("moi", "Camille Dupont", "12345", "a@b", "@x", "x" * 61):
            self.assertEqual(self.propose(name=bad)[0], 400, bad)
        self.assertEqual(self.state()["proposals"], [])
        for i, ok in enumerate(("a.b@exemple.org", "06 12 34 56 78", "+33 6 12 34 56 78", "@camille_d", "t.me/camille", "insta @camille, ou 0612345678")):
            self.assertEqual(self.propose(name=ok, data=dict(CLASS, title=f"Cours {i}"))[0], 200, ok)

    def test_honeypot_blocks_bots(self):
        self.assertEqual(self.propose(website="http://spam")[0], 400)
        self.assertEqual(self.state()["proposals"], [])

    def test_broken_or_huge_messages(self):
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals", raw=b"{not json")[0], 400)
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals", raw=b"[1,2]")[0], 400)
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals", raw=b"x" * 20001)[0], 413)

    def test_name_is_visible_to_admins_only(self):
        ada = self.first_admin()
        self.propose(name="@zelie_secret")
        self.assertNotIn("name", self.state()["proposals"][0])
        self.assertNotIn("@zelie_secret", json.dumps(self.state(), ensure_ascii=False))
        self.assertNotIn("name", self.state(token="wrong-link")["proposals"][0])
        self.assertEqual(self.state(token=ada)["proposals"][0]["name"], "@zelie_secret")

    def test_edit_and_delete_need_an_existing_class(self):
        self.assertEqual(self.propose(kind="edit", target=99, data=dict(CLASS))[0], 404)
        self.assertEqual(self.propose(kind="del", target=99)[0], 404)
        self.assertEqual(self.propose(kind="del", target="1")[0], 404)

    def test_edit_must_change_something(self):
        ada = self.first_admin()
        self.propose()
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        cid = self.state()["classes"][0]["id"]
        self.assertEqual(self.propose(kind="edit", target=cid, data=dict(CLASS))[0], 400)


class Deciding(Base):
    def setUp(self):
        super().setUp()
        self.ada = self.first_admin()

    def decide(self, n, ok, token=None, uni="jussieu"):
        return self.call("POST", f"/api/u/{uni}/proposals/{n}/decide", {"ok": ok}, token or self.ada)

    def test_only_admins_decide(self):
        self.propose()
        for token in (None, "wrong", self.owner):
            self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, token)[0], 403)
        self.assertEqual(self.state()["classes"], [])

    def test_accepting_an_addition_puts_it_in_the_calendar(self):
        self.propose()
        self.assertEqual(self.decide(1, True)[0], 200)
        st = self.state()
        self.assertEqual({k: v for k, v in st["classes"][0].items() if k != "id"},
                         dict(CLASS, type="", inout="", gear="", tbc=""))  # fields nobody filled in are empty
        self.assertEqual(st["proposals"][0]["status"], "a")
        self.assertEqual(self.state(token=self.ada)["proposals"][0]["decBy"], "Ada")
        self.assertNotIn("decBy", st["proposals"][0])

    def test_refusing_changes_nothing(self):
        self.propose()
        self.assertEqual(self.decide(1, False)[0], 200)
        st = self.state()
        self.assertEqual((st["classes"], st["proposals"][0]["status"]), ([], "r"))

    def test_a_proposal_is_decided_once(self):
        self.propose()
        self.decide(1, True)
        self.assertEqual(self.decide(1, True)[0], 409)
        self.assertEqual(self.decide(1, False)[0], 409)
        self.assertEqual(len(self.state()["classes"]), 1)

    def test_unknown_proposal_and_bad_decision(self):
        self.assertEqual(self.decide(7, True)[0], 404)
        self.propose()
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": "yes"}, self.ada)[0], 400)

    def test_accepted_edit_changes_the_class(self):
        self.propose()
        self.decide(1, True)
        cid = self.state()["classes"][0]["id"]
        s, j = self.propose(kind="edit", target=cid, data=dict(CLASS, start="15:00", room="Amphi 2"))
        self.assertEqual((s, j["n"]), (200, 2))
        p = self.state()["proposals"][1]
        self.assertEqual((p["was"]["start"], p["data"]["start"]), ("14:00", "15:00"))
        self.assertEqual(self.state()["classes"][0]["start"], "14:00")  # unchanged until accepted
        self.decide(2, True)
        c = self.state()["classes"][0]
        self.assertEqual((c["id"], c["start"], c["room"]), (cid, "15:00", "Amphi 2"))

    def test_accepted_deletion_removes_the_class(self):
        self.propose()
        self.decide(1, True)
        cid = self.state()["classes"][0]["id"]
        self.assertEqual(self.propose(kind="del", target=cid)[1]["n"], 2)
        self.decide(2, True)
        self.assertEqual(self.state()["classes"], [])

    def test_cannot_accept_a_change_to_a_class_that_is_gone(self):
        self.propose()
        self.decide(1, True)
        cid = self.state()["classes"][0]["id"]
        self.propose(kind="edit", target=cid, data=dict(CLASS, start="15:00"))  # 2
        self.propose(kind="del", target=cid)  # 3
        self.decide(3, True)
        self.assertEqual(self.decide(2, True)[0], 409)
        self.assertEqual(self.decide(2, False)[0], 200)

    def fix(self, n, data, token=None):
        """An admin accepts that proposal as they corrected it."""
        return self.call("POST", f"/api/u/jussieu/proposals/{n}/decide", {"ok": True, "data": data}, token or self.ada)

    def test_an_admin_corrects_an_addition_before_accepting_it(self):
        self.propose()
        self.assertEqual(self.fix(1, dict(CLASS, room="Amphi 2", start="15:00"))[0], 200)
        st = self.state()
        c, p = st["classes"][0], st["proposals"][0]
        self.assertEqual((c["room"], c["start"], c["title"]), ("Amphi 2", "15:00", CLASS["title"]))
        self.assertEqual((p["status"], p["edited"], p["data"]["room"]), ("a", True, "Amphi 2"))  # what went online
        row = self.app.tx(lambda c: c.execute("SELECT orig FROM proposals WHERE n=1").fetchone())
        self.assertEqual(json.loads(row["orig"])["room"], CLASS["room"])  # what was proposed is kept
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/1/undo", {}, self.ada)[0], 200)
        self.assertEqual(self.state()["classes"], [])

    def test_an_admin_corrects_a_change_before_accepting_it(self):
        self.propose()
        self.decide(1, True)
        cid = self.state()["classes"][0]["id"]
        self.propose(kind="edit", target=cid, data=dict(CLASS, start="15:00"))
        self.assertEqual(self.fix(2, dict(CLASS, start="15:30", end="17:00"))[0], 200)
        c = self.state()["classes"][0]
        self.assertEqual((c["id"], c["start"], c["end"]), (cid, "15:30", "17:00"))
        self.assertTrue(self.state()["proposals"][1]["edited"])
        self.call("POST", "/api/u/jussieu/proposals/2/undo", {}, self.ada)  # back to what it was before the change
        self.assertEqual(self.state()["classes"][0]["start"], "14:00")

    def test_accepting_it_as_it_was_is_not_a_correction(self):
        self.propose()
        self.assertEqual(self.fix(1, dict(CLASS))[0], 200)
        p = self.state()["proposals"][0]
        self.assertEqual((p["status"], p["edited"]), ("a", False))
        self.propose(data=dict(CLASS, title="Autre"))
        self.decide(2, True)
        self.assertFalse(self.state()["proposals"][1]["edited"])

    def test_a_bad_correction_leaves_the_proposal_waiting(self):
        self.propose()
        for bad in (dict(CLASS, title=""), dict(CLASS, start="25:00"), dict(CLASS, end="13:00"), "x", []):
            self.assertEqual(self.fix(1, bad)[0], 400, bad)
        for token in (None, "wrong", self.owner):
            self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/1/decide",
                                       {"ok": True, "data": dict(CLASS, room="9")}, token)[0], 403)
        st = self.state()
        self.assertEqual((st["classes"], st["proposals"][0]["status"], st["proposals"][0]["edited"]), ([], "p", False))

    def test_a_deletion_is_not_corrected_and_a_refusal_keeps_what_was_proposed(self):
        self.propose()
        self.decide(1, True)
        cid = self.state()["classes"][0]["id"]
        self.propose(kind="del", target=cid)
        self.assertEqual(self.fix(2, dict(CLASS, room="9"))[0], 400)
        self.assertEqual(len(self.state()["classes"]), 1)
        self.propose(data=dict(CLASS, title="Autre"))
        self.call("POST", "/api/u/jussieu/proposals/3/decide", {"ok": False, "data": dict(CLASS, title="Changé")}, self.ada)
        p = self.state()["proposals"][2]
        self.assertEqual((p["status"], p["edited"], p["data"]["title"]), ("r", False, "Autre"))


class Spam(Base):
    RATE = dict(rate_max=3, rate_window=600, rate_gap=0)

    def test_limit_per_address(self):
        for i in range(3):
            self.assertEqual(self.propose(data=dict(CLASS, title=f"Cours {i}"))[0], 200)
        s, j = self.propose(data=dict(CLASS, title="Cours de trop"))
        self.assertEqual(s, 429)
        self.assertGreater(j["wait"], 0)
        self.assertEqual(len(self.state()["proposals"]), 3)

    def test_refused_proposals_do_not_use_up_the_limit(self):
        for _ in range(5):
            self.propose(data=dict(CLASS, title=""))
        self.assertEqual(self.propose()[0], 200)

    def test_admins_are_not_limited(self):
        ada = self.first_admin()
        for i in range(6):
            self.assertEqual(self.propose(token=ada, data=dict(CLASS, title=f"Cours {i}"))[0], 200)

    def test_forwarded_address_is_ignored_unless_proxy_is_trusted(self):
        for i in range(3):
            self.propose(data=dict(CLASS, title=f"Cours {i}"))
        s, _ = self.call("POST", "/api/u/jussieu/proposals", {"kind": "add", "data": dict(CLASS, title="Faux"), "name": "@moi"},
                         headers={"X-Forwarded-For": "9.9.9.9"})
        self.assertEqual(s, 429)


class SpamDefault(Base):
    RATE = {}  # the limits the real site runs with

    def test_two_changes_a_minute_per_address_then_wait(self):
        self.assertEqual(self.propose(data=dict(CLASS, title="A"))[0], 200)
        self.assertEqual(self.propose(data=dict(CLASS, title="B"))[0], 200)
        s, j = self.propose(data=dict(CLASS, title="C"))
        self.assertEqual(s, 429)
        self.assertTrue(1 <= j["wait"] <= 61, j)
        self.assertEqual(len(self.state()["proposals"]), 2)

    def test_admins_are_not_limited(self):
        ada = self.first_admin()
        for i in range(6):
            self.assertEqual(self.propose(token=ada, data=dict(CLASS, title=f"Cours {i}"))[0], 200)


class SpamGap(Base):
    RATE = dict(rate_max=100, rate_window=600, rate_gap=30)

    def test_pause_between_two_proposals(self):
        self.assertEqual(self.propose()[0], 200)
        s, j = self.propose(data=dict(CLASS, title="Trop vite"))
        self.assertEqual(s, 429)
        self.assertTrue(0 < j["wait"] <= 31)


class Admins(Base):
    def setUp(self):
        super().setUp()
        self.ada = self.first_admin()

    def grow(self, n):
        """Return n active admin links (Ada first), each newcomer voted in by everyone already there."""
        tokens = [self.ada]
        for i in range(n - 1):
            mid, status, tok = self.add_admin(tokens[0], f"Admin {i + 2}")
            for t in tokens[1:]:
                if status == "open":
                    status = self.vote(t, mid, True)[1]["status"]
            self.assertEqual(status, "passed")
            tokens.append(tok)
        return tokens

    def test_only_admins_see_admins_and_votes(self):
        self.add_admin(self.ada, "Bob")
        st = self.state()
        self.assertNotIn("admins", st)
        self.assertNotIn("motions", st)
        self.assertNotIn("Bob", json.dumps(st))
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "Eve"})[0], 403)
        self.assertEqual(self.vote("wrong", 1, True)[0], 403)

    def test_one_admin_is_a_majority_alone(self):
        _, status, bob = self.add_admin(self.ada, "Bob")
        self.assertEqual(status, "passed")
        self.assertTrue(self.is_admin(bob))

    def test_two_admins_must_both_agree(self):
        ada, bob = self.grow(2)
        mid, status, cleo = self.add_admin(ada, "Cleo")
        self.assertEqual(status, "open")
        self.assertFalse(self.is_admin(cleo))  # the link exists but does nothing yet
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "X"}, cleo)[0], 403)
        m = self.state(token=bob)["motions"][0]
        self.assertEqual((m["yes"], m["no"], m["need"], m["active"], m["mine"]), (1, 0, 2, 2, None))
        self.assertEqual(self.vote(bob, mid, True)[1]["status"], "passed")
        self.assertTrue(self.is_admin(cleo))

    def test_three_admins_need_two(self):
        ada, bob, cleo = self.grow(3)
        mid, status, dan = self.add_admin(ada, "Dan")
        self.assertEqual(status, "open")
        self.assertEqual(self.vote(bob, mid, True)[1]["status"], "passed")
        self.assertTrue(self.is_admin(dan))
        self.assertEqual(self.vote(cleo, mid, False)[0], 409)  # closed

    def test_candidate_is_refused_when_a_majority_is_impossible(self):
        ada, bob = self.grow(2)
        mid, _, cleo = self.add_admin(ada, "Cleo")
        self.assertEqual(self.vote(bob, mid, False)[1]["status"], "rejected")
        self.assertFalse(self.is_admin(cleo))
        self.assertEqual(self.vote(bob, mid, True)[0], 409)

    def test_four_admins_two_against_is_a_refusal(self):
        a, b, c, d = self.grow(4)
        mid, _, eve = self.add_admin(a, "Eve")
        self.assertEqual(self.vote(b, mid, False)[1]["status"], "open")
        self.assertEqual(self.vote(c, mid, False)[1]["status"], "rejected")
        self.assertFalse(self.is_admin(eve))

    def test_a_vote_can_be_changed_while_open_and_counts_once(self):
        a, b, c, d = self.grow(4)
        mid, _, eve = self.add_admin(a, "Eve")
        self.assertEqual(self.vote(b, mid, False)[1]["status"], "open")
        self.assertEqual(self.vote(b, mid, True)[1]["status"], "open")
        self.assertEqual(self.vote(b, mid, True)[1]["status"], "open")  # voting twice is still one vote
        m = self.state(token=b)["motions"][0]
        self.assertEqual((m["yes"], m["no"], m["mine"]), (2, 0, True))
        self.assertEqual(self.vote(c, mid, True)[1]["status"], "passed")

    def test_revoking_needs_a_majority(self):
        ada, bob, cleo, dan, eve = self.grow(5)
        bob_id = [a for a in self.state(token=ada)["admins"] if a["label"] == "Admin 2"][0]["id"]
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": bob_id}, ada)
        self.assertEqual((s, j["status"], j["code"]), (200, "open", None))
        self.assertTrue(self.is_admin(bob))
        s, _ = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": bob_id}, cleo)
        self.assertEqual(s, 409)  # one vote at a time per person
        self.assertEqual(self.vote(cleo, j["id"], True)[1]["status"], "open")
        self.assertEqual(self.vote(dan, j["id"], True)[1]["status"], "passed")  # three of five
        self.assertFalse(self.is_admin(bob))
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, bob)[0], 403)
        self.assertEqual(self.vote(bob, j["id"], False)[0], 403)
        self.assertEqual([a["label"] for a in self.state(token=ada)["admins"]], ["Ada", "Admin 3", "Admin 4", "Admin 5"])

    def test_the_person_concerned_can_vote_against_their_revocation(self):
        ada, bob, cleo, dan, eve = self.grow(5)
        bob_id = self.state(token=ada)["admins"][1]["id"]
        mid = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": bob_id}, ada)[1]["id"]
        self.assertEqual(self.vote(bob, mid, False)[1]["status"], "open")
        self.assertEqual(self.vote(cleo, mid, False)[1]["status"], "open")
        self.assertEqual(self.vote(dan, mid, False)[1]["status"], "rejected")  # three of five can no longer agree
        self.assertTrue(self.is_admin(bob))

    def test_revoked_admins_no_longer_count_in_open_votes(self):
        a, b, c, d, e = self.grow(5)
        add_id, _, eve = self.add_admin(e, "Eve")  # e: yes (1 of 5)
        e_id = self.state(token=a)["admins"][4]["id"]
        rev = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": e_id}, a)[1]["id"]
        self.vote(b, rev, True)
        self.assertEqual(self.vote(c, rev, True)[1]["status"], "passed")
        m = [m for m in self.state(token=a)["motions"] if m["id"] == add_id][0]
        self.assertEqual((m["status"], m["yes"], m["active"]), ("open", 0, 4))  # e's vote left with e
        self.assertFalse(self.is_admin(eve))

    def test_revoking_unknown_or_inactive_admin(self):
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": 999}, self.ada)[0], 404)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": "1"}, self.ada)[0], 404)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "coup"}, self.ada)[0], 400)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": ""}, self.ada)[0], 400)
        self.assertEqual(self.vote(self.ada, 999, True)[0], 404)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions/1/vote", {"yes": 1}, self.ada)[0], 400)

    # ---- a new admin gets a number, and the number makes the link
    def invite(self, by, label="Bob"):
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": label}, by)
        self.assertEqual(s, 200, j)
        return j

    def rows(self, sql, *args):
        c = sqlite3.connect(self.path)
        out = c.execute(sql, args).fetchall()
        c.commit()
        c.close()
        return out

    def test_proposing_gives_a_number_and_no_link(self):
        j = self.invite(self.ada)
        self.assertEqual(sorted(j), ["code", "id", "status"])
        self.assertRegex(j["code"], r"^\d{12}$")
        self.assertNotIn(j["code"], json.dumps(self.state(token=self.ada)))  # shown once, never again

    def test_the_number_makes_the_link_once(self):
        j = self.invite(self.ada)
        bob = self.join(j["code"])
        self.assertTrue(self.is_admin(bob))
        self.join(j["code"], want=403)  # used: whoever kept the number can do nothing with it
        self.assertTrue(self.is_admin(bob))

    def test_the_number_can_be_typed_with_spaces(self):
        code = self.invite(self.ada)["code"]
        self.assertTrue(self.is_admin(self.join(f" {code[:4]} {code[4:8]}\u00a0{code[8:]} ")))

    def test_nobody_is_an_admin_before_the_number_is_used(self):
        j = self.invite(self.ada)
        st = self.state(token=self.ada)
        self.assertEqual(j["status"], "passed")  # Ada alone is a majority
        self.assertEqual([(a["label"], a["status"]) for a in st["admins"]], [("Ada", "active"), ("Bob", "invited")])
        self.assertFalse(st["motions"][0]["used"])
        # Bob does not count yet: Ada still decides alone, so a number that is never used blocks nothing
        self.assertEqual(self.invite(self.ada, "Cleo")["status"], "passed")
        bob = self.join(j["code"])
        st = self.state(token=bob)
        self.assertEqual([(a["label"], a["status"]) for a in st["admins"]][:2], [("Ada", "active"), ("Bob", "active")])
        self.assertTrue([m for m in st["motions"] if m["label"] == "Bob"][0]["used"])

    def test_the_number_used_before_the_vote_is_won(self):
        ada, bob = self.grow(2)
        j = self.invite(ada, "Cleo")
        self.assertEqual(j["status"], "open")
        cleo = self.join(j["code"])
        self.assertFalse(self.is_admin(cleo))  # the link exists but does nothing yet
        self.assertTrue(self.state(token=bob)["motions"][0]["used"])
        self.assertEqual(self.vote(bob, j["id"], True)[1]["status"], "passed")
        self.assertTrue(self.is_admin(cleo))

    def test_a_refused_candidate_cannot_use_the_number(self):
        ada, bob = self.grow(2)
        j = self.invite(ada, "Cleo")
        self.assertEqual(self.vote(bob, j["id"], False)[1]["status"], "rejected")
        self.join(j["code"], want=403)

    def test_a_number_not_used_yet_can_be_revoked(self):
        j = self.invite(self.ada)
        bob_id = [a for a in self.state(token=self.ada)["admins"] if a["label"] == "Bob"][0]["id"]
        s, r = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": bob_id}, self.ada)
        self.assertEqual((s, r["status"]), (200, "passed"))
        self.join(j["code"], want=403)
        self.assertEqual([a["label"] for a in self.state(token=self.ada)["admins"]], ["Ada"])

    def test_a_number_dies_after_a_week(self):
        ada, bob = self.grow(2)
        won, waiting = self.invite(ada, "Cleo"), self.invite(ada, "Dan")
        self.vote(bob, won["id"], True)
        self.rows("UPDATE admins SET code_until=code_until-? WHERE code IS NOT NULL", server.CODE_DAYS * 86400000 + 1000)
        self.join(won["code"], want=403)
        self.join(waiting["code"], want=403)
        st = self.state(token=ada)
        self.assertEqual([a["label"] for a in st["admins"]], ["Ada", "Admin 2"])
        self.assertEqual({m["label"]: m["status"] for m in st["motions"] if m["label"] in ("Cleo", "Dan")},
                         {"Cleo": "passed", "Dan": "rejected"})
        self.assertEqual(self.vote(bob, waiting["id"], True)[0], 409)

    def test_a_number_works_in_its_university_only(self):
        self.new_uni({"name": "Nanterre", "places": []})
        j = self.invite(self.ada)
        self.join(j["code"], uni="nanterre", want=403)
        self.join(j["code"], uni="nowhere", want=404)
        self.assertTrue(self.is_admin(self.join(j["code"])))

    def test_wrong_numbers_are_limited_per_address(self):
        j = self.invite(self.ada)
        for bad in ("", "12", "abcd", None, 5, "0" * 12, "1" * 12, "2" * 12, "3" * 12, "4" * 12):
            self.assertEqual(self.call("POST", "/api/u/jussieu/join", {"code": bad})[0], 403)
        s, r = self.call("POST", "/api/u/jussieu/join", {"code": j["code"]})  # even the right one, now
        self.assertEqual(s, 429)
        self.assertGreater(r["wait"], 3000)
        self.assertFalse(self.state(token=self.ada)["motions"][0]["used"])
        self.app.misses.clear()  # an hour later
        self.assertTrue(self.is_admin(self.join(j["code"])))

    def test_only_fingerprints_of_numbers_and_links_are_stored(self):
        j = self.invite(self.ada)
        dump = lambda: json.dumps(self.rows("SELECT * FROM admins"))
        self.assertNotIn(j["code"], dump())
        bob = self.join(j["code"])
        self.assertNotIn(bob, dump())
        self.assertEqual(self.rows("SELECT code, code_until IS NOT NULL FROM admins WHERE label='Bob'"), [(None, 1)])

    def test_a_database_from_before_the_numbers(self):
        _, _, old = self.add_admin(self.ada, "Bob")
        self.srv.shutdown()
        self.srv.server_close()
        c = sqlite3.connect(self.path)  # the table as the earlier versions made it, with a candidate waiting for votes
        c.executescript("""ALTER TABLE admins RENAME TO a2;
            CREATE TABLE admins(id INTEGER PRIMARY KEY AUTOINCREMENT, uni TEXT NOT NULL, label TEXT NOT NULL,
              token TEXT NOT NULL UNIQUE, status TEXT NOT NULL, ts INTEGER NOT NULL);
            INSERT INTO admins SELECT id,uni,label,token,status,ts FROM a2; DROP TABLE a2;""")
        c.execute("INSERT INTO admins(uni,label,token,status,ts) VALUES('jussieu','Cleo',?,'pending',1)", (server.sha("cleo-link-of-before"),))
        cleo_id = c.execute("SELECT id FROM admins WHERE label='Cleo'").fetchone()[0]
        c.execute("INSERT INTO motions(uni,kind,target,author,ts) VALUES('jussieu','add',?,1,1)", (cleo_id,))
        c.commit()
        c.close()
        self.app = server.App(self.path, **self.RATE)
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.assertTrue(self.is_admin(self.ada) and self.is_admin(old))
        mid = [m for m in self.state(token=self.ada)["motions"] if m["label"] == "Cleo"][0]
        self.assertTrue(mid["used"])  # a link made before: nothing to type
        self.vote(self.ada, mid["id"], True)
        self.assertEqual(self.vote(old, mid["id"], True)[1]["status"], "passed")
        self.assertTrue(self.is_admin("cleo-link-of-before"))
        dan = self.invite(self.ada, "Dan")  # and the numbers work on that database
        self.vote(old, dan["id"], True)
        self.assertTrue(self.is_admin(self.join(dan["code"])))

    def test_a_number_still_works_on_the_sixth_day(self):
        j = self.invite(self.ada)
        self.rows("UPDATE admins SET code_until=code_until-? WHERE code IS NOT NULL", (server.CODE_DAYS - 1) * 86400000)
        self.assertTrue(self.is_admin(self.join(j["code"])))

    def test_the_admins_never_become_fewer_than_four(self):
        def ask(by, label):
            target = [a for a in self.state(token=by)["admins"] if a["label"] == label][0]["id"]
            return self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": target}, by)
        s, j = ask(self.ada, "Ada")
        self.assertEqual(s, 409, j)  # alone, Ada cannot even give up her own link
        self.assertIn("plus de 4 admins", j["error"])
        a, b, c, d = self.grow(4)
        self.assertEqual(ask(a, "Admin 2")[0], 409)
        self.assertEqual([x["rev"] for x in self.state(token=a)["admins"]], [False] * 4)
        mid, status, e = self.add_admin(a, "Admin 5")
        self.vote(b, mid, True), self.vote(c, mid, True)
        self.assertEqual([x["rev"] for x in self.state(token=a)["admins"]], [True] * 5)
        one, two = ask(a, "Admin 2")[1], ask(a, "Admin 3")[1]  # five: one may go, and only one
        self.vote(d, one["id"], True), self.vote(d, two["id"], True)
        self.assertEqual(self.vote(e, one["id"], True)[1]["status"], "passed")
        st = self.state(token=a)
        self.assertEqual([x["label"] for x in st["admins"]], ["Ada", "Admin 3", "Admin 4", "Admin 5"])
        self.assertEqual([m["status"] for m in st["motions"] if m["id"] == two["id"]], ["rejected"])  # it fell: they are four
        self.assertEqual(self.vote(e, two["id"], True)[0], 409)
        self.assertEqual(ask(a, "Admin 3")[0], 409)

    def test_owner_can_restart_a_university_left_without_admins(self):
        self.rows("UPDATE admins SET status='revoked'")  # no vote leads there any more: only what is done on the server
        self.assertFalse(self.is_admin(self.ada))
        self.assertTrue(self.is_admin(self.first_admin(label="Zoé")))


class Coms(Base):
    """Admins keep the calendar, coms keep the wall. Each kind chooses its own; each can remove one of the other."""
    POST = {"kind": "annonce", "data": {"title": "AG jeudi"}}

    def setUp(self):
        super().setUp()
        self.ada, self.cy = self.name("admin", "Ada"), self.name("com", "Cy")

    def team(self, role, n):
        """n links of that kind, the first named in setUp, the others typed in by the owner."""
        return [self.ada if role == "admin" else self.cy] + [self.name(role, f"{role} {i}") for i in range(2, n + 1)]

    def ident(self, label):
        return [a["id"] for a in self.wall(self.cy)["admins"] if a["label"] == label][0]

    def ask(self, by, label, want=200):
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": self.ident(label)}, by)
        self.assertEqual(s, want, j)
        return j

    def test_the_counts_of_the_constitution(self):
        table = {1: (1, 1, 1), 3: (2, 1, 2), 5: (3, 2, 4), 6: (4, 2, 4), 10: (6, 4, 7), 15: (8, 5, 10)}
        for n, (half, third, two_thirds) in table.items():
            self.assertEqual(server.needed("add", "com", "com", n), half)
            self.assertEqual(server.needed("revoke", "admin", "admin", n), half)
            self.assertEqual(server.needed("revoke", "admin", "com", n), third, n)
            self.assertEqual(server.needed("revoke", "com", "admin", n), two_thirds, n)

    def test_the_wall_is_the_coms_and_the_calendar_is_the_admins(self):
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, self.cy)[0], 200)
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, self.ada)[0], 403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/items/1/delete", {}, self.ada)[0], 403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/files", raw=b"%PDF-1.4 x", token=self.ada)[0], 403)
        self.assertEqual(self.propose(token=self.cy)[1]["applied"], False)  # a com proposes like anyone
        self.assertEqual(self.propose(token=self.ada, data=dict(CLASS, title="Autre"))[1]["applied"], True)
        self.assertEqual(self.call("POST", "/api/u/jussieu/rooms", {"op": "add", "rooms": ["Atrium 1"]}, self.cy)[0], 403)
        self.assertEqual(self.call("POST", "/api/u/jussieu/rollback", {"from": 1}, self.cy)[0], 403)
        self.assertIsNone(self.state(token=self.cy)["admin"])  # on the calendar, a com is anyone
        self.assertTrue(self.is_admin(self.ada))

    def test_an_admin_reads_the_journal_and_undoes_nothing(self):
        ts = self.call("POST", "/api/u/jussieu/items", self.POST, self.cy)[1]["ts"]
        s, j = self.call("POST", "/api/u/jussieu/items/1", {"data": {"title": "AG vendredi"}, "ts": ts}, self.cy)
        self.assertEqual(s, 200, j)
        w = self.wall(self.ada)
        self.assertEqual((w["admin"]["role"], [l["what"] for l in w["log"]]), ("admin", ["edit", "add"]))
        self.assertEqual(self.call("POST", f"/api/u/jussieu/log/{w['log'][0]['id']}/revert", {}, self.ada)[0], 403)
        self.assertNotIn("log", self.wall())

    def test_each_kind_elects_its_own(self):
        cy, cleo = self.team("com", 2)
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "Dan"}, cy)
        self.assertEqual((s, j["status"]), (200, "open"))
        m = self.wall(self.ada)["motions"][0]
        self.assertEqual((m["role"], m["body"], m["need"], m["active"]), ("com", "com", 2, 2))
        self.assertEqual(self.vote(self.ada, j["id"], True)[0], 403)  # the admins do not vote there
        self.assertEqual(self.vote(cleo, j["id"], True)[1]["status"], "passed")
        dan = self.join(j["code"])
        self.assertEqual(self.wall(dan)["admin"]["role"], "com")
        self.assertFalse(self.is_admin(dan))
        # and what an admin proposes is an admin, voted by the admins alone
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "Eve"}, self.ada)
        self.assertEqual(j["status"], "passed")
        eve = self.join(j["code"])
        self.assertTrue(self.is_admin(eve))
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, eve)[0], 403)
        self.assertEqual(self.wall(cy)["motions"][0]["body"], "admin")

    def test_coms_revoke_a_com_at_the_majority(self):
        coms = self.team("com", 7)
        j = self.ask(coms[0], "com 3")
        for t in coms[3:5]:
            self.assertEqual(self.vote(t, j["id"], True)[1]["status"], "open")
        self.assertEqual(self.vote(coms[5], j["id"], True)[1]["status"], "passed")  # four of seven
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, coms[2])[0], 403)

    def test_the_coms_never_become_fewer_than_six(self):
        coms = self.team("com", 6)
        self.assertIn("plus de 6 coms", self.ask(coms[0], "com 2", want=409)["error"])
        self.assertEqual([a["rev"] for a in self.wall(coms[0])["admins"] if a["role"] == "com"], [False] * 6)
        self.team("admin", 4)
        self.assertIn("plus de 6 coms", self.ask(self.ada, "com 2", want=409)["error"])  # nor by the admins
        coms.append(self.name("com", "com 7"))
        self.assertEqual(self.ask(coms[0], "com 2")["status"], "open")

    def test_nobody_is_both(self):
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "ada"}, self.cy)
        self.assertEqual(s, 409, j)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "CY"}, self.ada)[0], 409)
        self.name("com", "Ada", want=409)
        self.name("admin", "Cy", want=409)
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "Cy"}, self.cy)[0], 200)

    def test_a_third_of_the_admins_removes_a_com_however_few_they_are(self):
        admins, coms = self.team("admin", 3), self.team("com", 8)
        self.assertEqual({a["rev"] for a in self.wall(self.ada)["admins"] if a["role"] == "com"}, {True})
        self.assertEqual(self.ask(self.ada, "com 2")["status"], "passed")  # a third of three is one: no fewest voices
        admins.append(self.name("admin", "admin 4"))
        j = self.ask(self.ada, "Cy")
        m = self.wall(self.cy)["motions"][0]
        self.assertEqual((m["need"], m["active"], m["body"], m["role"], m["status"]), (2, 4, "admin", "com", "open"))
        self.assertEqual(self.vote(self.cy, j["id"], False)[0], 403)  # the com concerned has no voice in it
        self.assertEqual(self.vote(admins[3], j["id"], True)[1]["status"], "passed")
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, self.cy)[0], 403)

    def test_a_third_of_ten_admins_is_four(self):
        admins, coms = self.team("admin", 10), self.team("com", 7)
        j = self.ask(admins[0], "Cy")
        self.assertEqual(self.wall(self.cy)["motions"][0]["need"], 4)
        for t in admins[1:7]:  # six against change nothing: four voices are still possible
            self.assertEqual(self.vote(t, j["id"], False)[1]["status"], "open")
        for t in admins[7:9]:
            self.assertEqual(self.vote(t, j["id"], True)[1]["status"], "open")
        self.assertEqual(self.vote(admins[9], j["id"], True)[1]["status"], "passed")

    def test_two_thirds_of_five_coms_is_four(self):
        coms, admins = self.team("com", 5), self.team("admin", 5)
        j = self.ask(self.cy, "Ada")  # no fewest voices: two thirds of however many they are
        self.assertEqual(self.state(token=self.ada)["motions"][0]["need"], 4)
        for t in coms[1:3]:
            self.assertEqual(self.vote(t, j["id"], True)[1]["status"], "open")
        self.assertTrue(self.is_admin(self.ada))
        self.assertEqual(self.vote(coms[3], j["id"], True)[1]["status"], "passed")
        self.assertFalse(self.is_admin(self.ada))

    def test_two_thirds_of_ten_coms_is_seven(self):
        coms, admins = self.team("com", 10), self.team("admin", 5)
        j = self.ask(self.cy, "Ada")
        for t in coms[1:4]:
            self.assertEqual(self.vote(t, j["id"], False)[1]["status"], "open")
        self.assertEqual(self.vote(coms[4], j["id"], False)[1]["status"], "rejected")  # seven are no longer possible
        self.assertTrue(self.is_admin(self.ada))

    def test_a_removal_falls_when_the_kind_concerned_is_at_its_smallest(self):
        admins, coms = self.team("admin", 4), self.team("com", 7)
        j = self.ask(self.ada, "com 2")  # the admins want com 2 gone...
        rev = self.ask(coms[0], "com 7")  # ...and meanwhile the coms revoke com 7: six are left
        for t in coms[2:5]:
            self.vote(t, rev["id"], True)
        m = [m for m in self.wall(self.cy)["motions"] if m["id"] == j["id"]][0]
        self.assertEqual((m["status"], len([a for a in self.wall(self.cy)["admins"] if a["role"] == "com"])), ("rejected", 6))
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, coms[1])[0], 200)

    def test_both_kinds_may_vote_on_the_same_person_separately(self):
        admins, coms = self.team("admin", 4), self.team("com", 7)
        a, b = self.ask(admins[0], "com 3"), self.ask(coms[0], "com 3")
        self.assertEqual((a["status"], b["status"]), ("open", "open"))
        self.ask(admins[1], "com 3", want=409)
        for t in coms[3:5]:
            self.vote(t, b["id"], True)
        self.assertEqual(self.vote(coms[5], b["id"], True)[1]["status"], "passed")

    def test_a_database_from_before_the_coms(self):
        self.srv.shutdown()
        self.srv.server_close()
        c = sqlite3.connect(self.path)  # the tables as they were: no kind of member, no kind of vote
        c.executescript("""DELETE FROM admins WHERE role='com';
            ALTER TABLE admins DROP COLUMN role; ALTER TABLE admins DROP COLUMN named; ALTER TABLE motions DROP COLUMN body;""")
        c.commit()
        c.close()
        self.app = server.App(self.path, **self.RATE)
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.assertTrue(self.is_admin(self.ada))  # whoever was an admin still is, and keeps the calendar
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, self.ada)[0], 403)
        cy = self.name("com", "Cy")  # the wall waits for its first com, typed in by the owner
        self.assertEqual(self.call("POST", "/api/u/jussieu/items", self.POST, cy)[0], 200)


class Universities(Base):
    def setUp(self):
        super().setUp()
        self.new_uni({"name": "Nanterre", "places": ["Hall"]})
        self.ada = self.first_admin("jussieu", "Ada")
        self.nora = self.first_admin("nanterre", "Nora")

    def test_each_university_has_its_own_numbers_and_calendar(self):
        self.assertEqual(self.propose("jussieu")[1]["n"], 1)
        self.assertEqual(self.propose("nanterre")[1]["n"], 1)
        self.assertEqual(self.propose("nanterre", data=dict(CLASS, title="Deux"))[1]["n"], 2)
        self.call("POST", "/api/u/nanterre/proposals/1/decide", {"ok": True}, self.nora)
        self.assertEqual(len(self.state("nanterre")["classes"]), 1)
        self.assertEqual(self.state("jussieu")["classes"], [])

    def test_an_admin_link_works_in_its_university_only(self):
        self.propose("nanterre")
        self.assertFalse(self.is_admin(self.ada, "nanterre"))
        self.assertEqual(self.call("POST", "/api/u/nanterre/proposals/1/decide", {"ok": True}, self.ada)[0], 403)
        self.assertEqual(self.call("POST", "/api/u/nanterre/motions", {"kind": "add", "label": "X"}, self.ada)[0], 403)
        nora_id = self.state("nanterre", self.nora)["admins"][0]["id"]
        self.assertEqual(self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": nora_id}, self.ada)[0], 404)

    def test_a_class_cannot_be_changed_from_another_university(self):
        self.propose("nanterre")
        self.call("POST", "/api/u/nanterre/proposals/1/decide", {"ok": True}, self.nora)
        cid = self.state("nanterre")["classes"][0]["id"]
        self.assertEqual(self.propose("jussieu", kind="del", target=cid)[0], 404)

    def test_votes_stay_inside_a_university(self):
        mid, _, _ = self.add_admin(self.nora, "Nils", "nanterre")
        self.assertEqual(self.vote(self.ada, mid, True, "jussieu")[0], 404)


class FreeToModify(Base):
    """An admin's own change is in the calendar at once; anyone else's waits for an admin. Any admin undoes one."""

    def titles(self):
        return [c["title"] for c in self.state()["classes"]]

    def undo(self, n, token):
        return self.call("POST", f"/api/u/jussieu/proposals/{n}/undo", {}, token)

    def test_no_calendar_is_open_to_all_any_more(self):
        self.assertNotIn("open", self.state()["uni"])
        self.assertEqual(self.call("POST", "/api/u/jussieu/mode", {"open": True}, self.first_admin())[0], 404)

    def test_an_admin_s_addition_applies_at_once_and_keeps_a_numbered_trace(self):
        s, j = self.put()
        self.assertEqual((s, j), (200, {"n": 1, "fresh": True, "applied": True}))
        st = self.state(token=self.keepers["jussieu"])
        self.assertEqual(self.titles(), ["Lecture collective"])
        p = st["proposals"][0]
        self.assertEqual((p["n"], p["status"], p["auto"], p["target"], p["decBy"]),
                         (1, "a", False, st["classes"][0]["id"], "Zoé"))

    def test_editing_and_deleting_apply_at_once(self):
        self.put()
        cid = self.state()["classes"][0]["id"]
        s, j = self.put(kind="edit", target=cid, data=dict(CLASS, title="Nouveau titre"))
        self.assertEqual((s, j["applied"]), (200, True))
        self.assertEqual(self.titles(), ["Nouveau titre"])
        s, j = self.put(kind="del", target=cid, data=None)
        self.assertEqual((s, j["n"]), (200, 3))
        self.assertEqual(self.titles(), [])

    def test_the_same_class_cannot_be_added_twice(self):
        self.put()
        s, j = self.put()
        self.assertEqual(s, 409)
        self.assertEqual(len(self.titles()), 1)

    def test_invalid_data_changes_nothing(self):
        s, _ = self.put(data=dict(CLASS, title=""))
        self.assertEqual(s, 400)
        st = self.state()
        self.assertEqual((st["classes"], st["proposals"]), ([], []))

    def test_honeypot_still_blocks(self):
        self.assertEqual(self.put(website="http://spam")[0], 400)
        self.assertEqual(self.titles(), [])

    def test_name_stays_hidden_from_the_public(self):
        ada = self.first_admin()
        self.propose(name="@sacha")
        self.assertNotIn("name", self.state()["proposals"][0])
        self.assertEqual(self.state(token=ada)["proposals"][0]["name"], "@sacha")

    def test_only_admins_undo(self):
        self.put()
        self.assertEqual(self.undo(1, None)[0], 403)
        self.assertEqual(self.undo(1, "not-a-real-token")[0], 403)
        self.assertEqual(len(self.titles()), 1)

    def test_admin_undoes_an_addition(self):
        ada = self.first_admin()
        self.put()
        self.assertEqual(self.undo(1, ada), (200, {"status": "u"}))
        st = self.state(token=ada)
        self.assertEqual(st["classes"], [])
        self.assertEqual((st["proposals"][0]["status"], st["proposals"][0]["decBy"]), ("u", "Ada"))

    def test_admin_undoes_an_edit(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.put(kind="edit", target=cid, data=dict(CLASS, title="Vandalisé", notes="x"))
        self.assertEqual(self.undo(2, ada)[0], 200)
        c = self.state()["classes"][0]
        self.assertEqual({k: c[k] for k in CLASS}, CLASS)

    def test_admin_undoes_a_deletion(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.put(kind="del", target=cid, data=None)
        self.assertEqual(self.titles(), [])
        self.assertEqual(self.undo(2, ada)[0], 200)
        c = self.state()["classes"][0]
        self.assertEqual({k: c[k] for k in CLASS}, CLASS)

    def test_a_change_is_undone_only_once(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.put(kind="del", target=cid, data=None)
        self.assertEqual(self.undo(2, ada)[0], 200)
        self.assertEqual(self.undo(2, ada)[0], 409)
        self.assertEqual(len(self.titles()), 1)
        self.assertEqual(self.undo(99, ada)[0], 404)

    def test_undoing_an_edit_of_a_class_deleted_since_is_refused(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.put(kind="edit", target=cid, data=dict(CLASS, title="Autre"))
        self.put(kind="del", target=cid, data=None)
        s, _ = self.undo(2, ada)
        self.assertEqual(s, 409)
        self.assertEqual(self.state()["proposals"][1]["status"], "a")

    def test_undoing_an_addition_already_deleted_just_marks_it(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.put(kind="del", target=cid, data=None)
        self.assertEqual(self.undo(1, ada)[0], 200)
        self.assertEqual(self.titles(), [])

    def test_a_change_from_anyone_else_waits_for_an_admin(self):
        ada = self.first_admin()
        s, j = self.propose()
        self.assertEqual((s, j["applied"]), (200, False))
        st = self.state()
        self.assertEqual((st["classes"], st["proposals"][0]["status"], st["proposals"][0]["auto"]), ([], "p", False))
        cid = self.put(data=dict(CLASS, title="Autre"))[1]["n"]
        for kind, data in (("edit", dict(CLASS, title="Changé")), ("del", None)):
            self.assertEqual(self.propose(kind=kind, target=self.state()["classes"][0]["id"], data=data)[1]["applied"], False)
        self.assertEqual(self.titles(), ["Autre"])
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        st = self.state()
        self.assertEqual((len(st["classes"]), st["proposals"][0]["auto"]), (2, False))

    def test_an_accepted_proposal_can_be_undone_too(self):
        ada = self.first_admin()
        self.propose()
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        self.assertEqual(self.undo(1, ada)[0], 200)
        self.assertEqual(self.titles(), [])

    def test_refused_and_waiting_proposals_cannot_be_undone(self):
        ada = self.first_admin()
        self.propose()
        self.assertEqual(self.undo(1, ada)[0], 409)
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": False}, ada)
        self.assertEqual(self.undo(1, ada)[0], 409)

    def test_an_admin_s_link_is_anyone_s_in_another_university(self):
        ada = self.first_admin()
        self.new_uni({"name": "Nanterre", "places": []})
        self.assertEqual(self.propose("nanterre", ada)[1]["applied"], False)
        self.assertEqual(self.state("nanterre")["classes"], [])
        self.assertEqual(self.call("POST", "/api/u/nanterre/proposals/1/undo", {}, ada)[0], 403)

    def test_forty_simultaneous_additions_all_land(self):
        out = []
        self.keepers["jussieu"] = self.first_admin(label="Zoé")

        def one(i):
            out.append(self.put(data=dict(CLASS, title=f"Cours {i}"))[1]["n"])

        threads = [threading.Thread(target=one, args=(i,)) for i in range(40)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(out), list(range(1, 41)))
        self.assertEqual(len(self.titles()), 40)


class WhenThingsGoWrong(Base):
    """The link of an admin went astray and the calendar is wrecked with it: another admin rewinds it."""

    def snapshot(self):
        return sorted(json.dumps({k: c[k] for k in list(CLASS) + ["id"]}, sort_keys=True) for c in self.state()["classes"])

    def rollback(self, first, token):
        return self.call("POST", "/api/u/jussieu/rollback", {"from": first}, token)

    def wreck(self):
        """Three honest classes (changes 1-3), then the stray link edits, deletes and spams (changes 4-8)."""
        for t in ("Maths", "Physique", "Histoire"):
            self.put(data=dict(CLASS, title=t))
        good = self.snapshot()
        ids = [c["id"] for c in self.state()["classes"]]
        self.put(kind="edit", target=ids[0], data=dict(CLASS, title="ANNULÉ !!!", notes="lol"))
        self.put(kind="edit", target=ids[0], data=dict(CLASS, title="ANNULÉ encore", start="03:00", end="04:00"))
        self.put(kind="del", target=ids[0], data=None)
        self.put(kind="del", target=ids[1], data=None)
        self.put(data=dict(CLASS, title="Pub pour mon site"))
        return good

    def test_one_rewind_brings_everything_back(self):
        ada = self.first_admin()
        good = self.wreck()
        self.assertNotEqual(self.snapshot(), good)
        s, j = self.rollback(4, ada)
        self.assertEqual((s, j), (200, {"undone": 5, "skipped": []}))
        self.assertEqual(self.snapshot(), good)  # same classes, same ids, same content
        st = self.state(token=ada)
        self.assertEqual([p["status"] for p in st["proposals"]], ["a", "a", "a", "u", "u", "u", "u", "u"])
        self.assertTrue(all(p["decBy"] == "Ada" for p in st["proposals"][3:]))

    def test_rewind_leaves_older_changes_alone(self):
        ada = self.first_admin()
        self.wreck()
        self.rollback(7, ada)  # only the second deletion and the spam
        st = self.state()
        self.assertEqual([p["status"] for p in st["proposals"]], ["a"] * 6 + ["u", "u"])
        self.assertEqual(sorted(c["title"] for c in st["classes"]), ["Histoire", "Physique"])

    def test_rewind_twice_does_nothing_more(self):
        ada = self.first_admin()
        good = self.wreck()
        self.rollback(4, ada)
        self.assertEqual(self.rollback(4, ada), (200, {"undone": 0, "skipped": []}))
        self.assertEqual(self.snapshot(), good)

    def test_rewind_to_the_very_beginning_empties_the_calendar(self):
        ada = self.first_admin()
        self.wreck()
        self.assertEqual(self.rollback(1, ada)[1]["undone"], 8)
        self.assertEqual(self.state()["classes"], [])

    def test_rewind_does_not_touch_waiting_or_refused_proposals(self):
        ada = self.first_admin()
        self.put(data=dict(CLASS, title="Maths"))
        self.propose(data=dict(CLASS, title="En attente"))
        self.propose(data=dict(CLASS, title="Refusée"))
        self.call("POST", "/api/u/jussieu/proposals/3/decide", {"ok": False}, ada)
        self.assertEqual(self.rollback(1, ada)[1], {"undone": 1, "skipped": []})
        self.assertEqual([p["status"] for p in self.state()["proposals"]], ["u", "p", "r"])

    def test_only_admins_rewind(self):
        good = self.wreck()
        after = self.snapshot()
        self.assertEqual(self.rollback(1, None)[0], 403)
        self.assertEqual(self.rollback(1, "not-a-real-token")[0], 403)
        self.assertEqual(self.snapshot(), after)
        self.assertNotEqual(after, good)

    def test_rewind_needs_a_real_number(self):
        ada = self.first_admin()
        self.wreck()
        before = self.snapshot()
        for bad in (0, -3, "4", None, 2.5, True):
            self.assertEqual(self.rollback(bad, ada)[0], 400, bad)
        self.assertEqual(self.call("POST", "/api/u/jussieu/rollback", {}, ada)[0], 400)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.rollback(999, ada), (200, {"undone": 0, "skipped": []}))

    def test_rewind_stays_inside_its_university(self):
        ada = self.first_admin()
        self.new_uni({"name": "Nanterre", "places": []})
        self.put(uni="nanterre", data=dict(CLASS, title="À Nanterre"))
        self.wreck()
        self.rollback(1, ada)
        self.assertEqual(len(self.state("nanterre")["classes"]), 1)
        self.assertEqual(self.call("POST", "/api/u/nanterre/rollback", {"from": 1}, ada)[0], 403)

    def test_a_deleted_class_comes_back_with_its_own_id(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.put(kind="del", target=cid, data=None)
        self.call("POST", "/api/u/jussieu/proposals/2/undo", {}, ada)
        self.assertEqual(self.state()["classes"][0]["id"], cid)


class Backups(Base):
    def test_backup_is_a_full_copy_taken_while_the_site_runs(self):
        import sqlite3
        ada = self.first_admin()
        self.propose(name="@sacha")
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        folder = tempfile.mkdtemp()
        out = server.backup(self.path, folder)
        self.propose(data=dict(CLASS, title="Après la sauvegarde"))  # the site keeps working
        c = sqlite3.connect(out)
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM classes").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT name FROM proposals").fetchall(), [("@sacha",)])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM admins WHERE status='active'").fetchone()[0], 1)
        finally:
            c.close()
        # a restored copy is a working calendar, with the same admin link
        again = server.App(str(out), **self.RATE)
        self.assertIsNone(again.new_owner_key)
        self.assertEqual(again.tx(lambda c: again.state(c, "jussieu", ada))["admin"]["label"], "Ada")
        for f in os.listdir(folder):
            os.unlink(os.path.join(folder, f))
        os.rmdir(folder)

    def test_only_the_newest_backups_are_kept(self):
        folder = tempfile.mkdtemp()
        for i in range(5):
            open(os.path.join(folder, f"calendrier-2026010{i}-000000.sqlite"), "w").close()
        open(os.path.join(folder, "autre-fichier.txt"), "w").close()
        out = server.backup(self.path, folder, keep=3)
        left = sorted(os.listdir(folder))
        self.assertEqual(len([f for f in left if f.startswith("calendrier-")]), 3)
        self.assertIn(out.name, left)
        self.assertIn("autre-fichier.txt", left)
        self.assertNotIn("calendrier-20260100-000000.sqlite", left)
        for f in left:
            os.unlink(os.path.join(folder, f))
        os.rmdir(folder)


class WhoProposes(Base):
    """Who proposes a change leaves a way to be reached, for the admins only; it is erased thirty days after the class."""

    def setUp(self):
        super().setUp()
        self.ada = self.first_admin()
        server.KEEP_CONTACT = 30  # the real rule, and no sweep on its own: the tests say which day it is
        self.addCleanup(setattr, server, "KEEP_CONTACT", 10 ** 5)
        self.app.forgot = float("inf")

    def names(self):
        return [p["name"] for p in self.state(token=self.ada)["proposals"]]

    def test_no_change_without_a_contact_except_an_admins(self):
        for over in ({}, {"kind": "edit", "target": 1}, {"kind": "del", "target": 1}):
            s, j = self.propose(name="  ", **over)
            self.assertEqual((s, j["error"]), (400, "Il manque un contact"))
        self.assertEqual(self.propose(name="signal : @moi")[0], 200)  # said their own way, as long as a contact is in it
        self.assertEqual(self.propose(token=self.ada, name="", data=dict(CLASS, title="Direct"))[0], 200)
        self.assertEqual(self.names(), ["signal : @moi", ""])
        self.assertNotIn("name", self.state()["proposals"][0])  # nobody else reads it

    def test_it_is_erased_thirty_days_after_the_class(self):
        import datetime
        day = datetime.date(2026, 11, 13)  # the day of CLASS
        self.propose(name="@aa")
        self.propose(name="@bb", data=dict(CLASS, date="2026-12-01"))
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, self.ada)
        self.propose(name="@cc", kind="edit", target=1, data=dict(CLASS, date="2026-12-01"))  # moved: its last day counts
        self.propose(name="@dd", kind="del", target=1)
        at = lambda days: self.app.tx(lambda c: self.app.forget(c, day + datetime.timedelta(days=days)))
        at(30)
        self.assertEqual(self.names(), ["@aa", "@bb", "@cc", "@dd"])
        at(31)
        self.assertEqual(self.names(), ["", "@bb", "@cc", ""])
        at(60)
        self.assertEqual(self.names(), ["", "", "", ""])
        self.assertEqual(len(self.state()["classes"]), 1)  # the class and the change stay: only the contact goes

    def test_what_was_written_before_this_rule_stays(self):
        self.propose(name="@camille")
        self.app.tx(lambda c: c.execute("UPDATE meta SET v=? WHERE k='contacts'", (str(server.now() + 1000),)))
        self.app.tx(lambda c: self.app.forget(c, __import__("datetime").date(2030, 1, 1)))
        self.assertEqual(self.names(), ["@camille"])


class RoomToConfirm(Base):
    """A class can be in the calendar while its room is asked for and not obtained: « salle à confirmer »."""

    def test_it_is_said_then_an_admin_confirms(self):
        ada = self.first_admin()
        self.assertEqual(self.propose(data=dict(CLASS, tbc="1"))[0], 200)
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        c = self.state()["classes"][0]
        self.assertEqual(c["tbc"], "1")
        self.assertEqual(self.call("GET", "/api/u/jussieu/wall")[1]["classes"], [])  # CLASS is over: not on the wall
        self.assertEqual(self.propose(token=ada, kind="edit", target=c["id"], data=dict(CLASS, tbc=""))[0], 200)
        self.assertEqual(self.state()["classes"][0]["tbc"], "")

    def test_nothing_else_than_yes_or_no(self):
        for bad in ("oui", "0", 1, True):
            self.assertEqual(self.propose(data=dict(CLASS, tbc=bad))[0], 400, bad)

    def test_the_wall_says_it_too(self):
        ada = self.first_admin()
        self.propose(token=ada, data=dict(CLASS, date="2099-01-02", tbc="1"))
        self.assertEqual(self.call("GET", "/api/u/jussieu/wall")[1]["classes"][0]["tbc"], "1")

    def test_a_long_name_is_kept_on_one_line(self):
        ada = self.first_admin()
        long = "Un nom " + "très " * 45 + "long"
        self.assertEqual(len(long), 236)
        self.assertEqual(self.propose(token=ada, data=dict(CLASS, title=long.replace(" long", "\n  long")))[0], 200)
        self.assertEqual(self.state()["classes"][0]["title"], long)


class Places(Base):
    """The places of a university (« Atrium ») are kept by its admins: any of them adds one or removes one."""
    START = ["Atrium", "Amphi", "À travers les barreaux"]
    MNHN = "Grande Galerie de l’Évolution (MNHN)"

    def places(self, op, place, token=None, uni="jussieu"):
        return self.call("POST", f"/api/u/{uni}/places", {"op": op, "place": place}, token)

    def test_an_admin_adds_a_place_and_everyone_sees_it(self):
        ada = self.first_admin()
        s, j = self.places("add", "  " + self.MNHN.replace(" (", "   (") + " ", ada)
        self.assertEqual((s, j["places"]), (200, self.START + [self.MNHN]))
        self.assertEqual(self.state()["uni"]["places"], self.START + [self.MNHN])

    def test_nobody_else_does(self):
        com = self.name("com", "Léa")
        for token in (None, "wrong", com, self.owner):
            self.assertEqual(self.places("add", "Muséum", token)[0], 403)
            self.assertEqual(self.places("remove", "Atrium", token)[0], 403)
        self.assertEqual(self.state()["uni"]["places"], self.START)

    def test_not_twice_whatever_the_capitals_or_the_apostrophe(self):
        ada = self.first_admin()
        self.assertEqual(self.places("add", self.MNHN, ada)[0], 200)
        for same in (self.MNHN.upper(), self.MNHN.replace("’", "'"), "atrium"):
            self.assertEqual(self.places("add", same, ada)[0], 409, same)
        for bad in ("", "   ", "Autre", "ailleurs", "x" * 91, 12, None):
            self.assertEqual(self.places("add", bad, ada)[0], 400, bad)
        self.assertEqual(self.places("vider", "Atrium", ada)[0], 400)
        self.assertEqual(self.state()["uni"]["places"], self.START + [self.MNHN])

    def test_no_more_than_forty(self):
        ada = self.first_admin()
        for k in range(37):
            self.assertEqual(self.places("add", f"Lieu {k}", ada)[0], 200)
        self.assertEqual(self.places("add", "Un de trop", ada)[0], 400)

    def test_removing_a_place_takes_its_rooms_off_the_list_and_leaves_the_classes(self):
        ada = self.first_admin()
        self.places("add", "Amphi Sud", ada)
        self.call("POST", "/api/u/jussieu/rooms", {"op": "add", "rooms": ["Atrium 249", "Amphi 25", "Amphi Sud 3", "Amphi"]}, ada)
        self.call("POST", "/api/u/jussieu/rooms", {"op": "pause", "rooms": ["Amphi 25", "Amphi Sud 3"]}, ada)
        self.assertEqual(self.propose(token=ada)[0], 200)  # CLASS is in « Amphi »
        s, j = self.places("remove", "amphi", ada)
        self.assertEqual(s, 200, j)
        self.assertEqual((j["places"], j["rooms"], j["paused"]),
                         (["Atrium", "À travers les barreaux", "Amphi Sud"], ["Atrium 249", "Amphi Sud 3"], ["Amphi Sud 3"]))
        self.assertEqual(self.state()["classes"][0]["place"], "Amphi")  # the class says where it is, as before
        self.assertEqual(self.places("remove", "Amphi", ada)[0], 404)
        self.assertEqual(self.places("add", "Amphi", ada)[0], 200)  # and back: its classes are under it again

    def rename(self, old, to, token):
        return self.call("POST", "/api/u/jussieu/places", {"op": "rename", "place": old, "to": to}, token)

    def test_a_new_name_is_written_on_its_classes_its_rooms_and_the_history(self):
        ada = self.first_admin()
        self.places("add", self.MNHN, ada)
        self.call("POST", "/api/u/jussieu/rooms", {"op": "add", "rooms": [self.MNHN + " Auditorium", "Atrium 249"]}, ada)
        self.call("POST", "/api/u/jussieu/rooms", {"op": "pause", "rooms": [self.MNHN + " Auditorium"]}, ada)
        there = dict(CLASS, place=self.MNHN.replace("’", "'").upper(), room="Auditorium")  # typed their own way
        self.assertEqual(self.propose(token=ada, data=there)[0], 200)                      # 1: in the calendar
        self.assertEqual(self.propose(token=ada, data=dict(CLASS, title="Ailleurs"))[0], 200)  # 2: in « Amphi », untouched
        cid = self.state()["classes"][0]["id"]
        self.assertEqual(self.propose(kind="edit", target=cid, data=dict(there, title="Autre nom"))[0], 200)  # 3: waiting
        s, j = self.rename(self.MNHN, "  Muséum ", ada)
        self.assertEqual((s, j["moved"]), (200, 1))
        self.assertEqual(j["places"], self.START + ["Muséum"])
        self.assertEqual((j["rooms"], j["paused"]), (["Muséum Auditorium", "Atrium 249"], ["Muséum Auditorium"]))
        st = self.state(token=ada)
        self.assertEqual([c["place"] for c in st["classes"]], ["Muséum", "Amphi"])
        self.assertEqual([(p["data"]["place"], (p["was"] or {}).get("place")) for p in st["proposals"]],
                         [("Muséum", None), ("Amphi", None), ("Muséum", "Muséum")])
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/3/decide", {"ok": True}, ada)[0], 200)
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/3/undo", {}, ada)[0], 200)  # taken back: still there
        c = self.state(token=ada)["classes"][0]
        self.assertEqual((c["title"], c["place"], c["room"], c["host"]), (CLASS["title"], "Muséum", "Auditorium", "@camille"))

    def test_a_rename_that_cannot_be(self):
        ada = self.first_admin()
        com = self.name("com", "Léa")
        for token in (None, com, self.owner):
            self.assertEqual(self.rename("Atrium", "Hall", token)[0], 403)
        self.assertEqual(self.rename("Nulle part", "Hall", ada)[0], 404)
        self.assertEqual(self.rename("Atrium", "amphi", ada)[0], 409)  # two places under one name
        for bad in ("", "  ", "Atrium", "Autre", "x" * 91, None):
            self.assertEqual(self.rename("Atrium", bad, ada)[0], 400, bad)
        self.assertEqual(self.state()["uni"]["places"], self.START)
        self.assertEqual(self.rename("atrium", "ATRIUM", ada)[1]["places"][0], "ATRIUM")  # its own name, written otherwise

    def test_places_belong_to_one_university(self):
        self.new_uni({"name": "Nanterre", "places": ["Bât. A"]})
        ada = self.first_admin()
        self.assertEqual(self.places("add", "Muséum", ada, uni="nanterre")[0], 403)
        self.places("add", "Muséum", ada)
        self.assertEqual(self.state("nanterre")["uni"]["places"], ["Bât. A"])


class PagesParse(unittest.TestCase):
    """A name declared twice stops a whole page: its script must at least read without an error (needs node)."""

    def test_the_script_of_each_page_has_no_syntax_error(self):
        import re, shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        here = os.path.dirname(os.path.abspath(server.__file__))
        for name in ("index.html", "calendrier.html"):
            with open(os.path.join(here, name), encoding="utf-8") as f:
                js = "\n".join(re.findall(r"<script>(.*?)</script>", f.read(), re.S))
            fd, path = tempfile.mkstemp(suffix=".mjs")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(js)
            self.addCleanup(os.unlink, path)
            r = subprocess.run([node, "--check", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, name + ": " + r.stderr[:400])


class Figures(Base):
    """« Stats »: the numbers of a university, and its visits counted without knowing anyone."""

    def stats(self, uni="jussieu"):
        return self.call("GET", f"/api/u/{uni}/stats")

    def visit(self, fresh=None, uni="jussieu", **more):
        return self.call("POST", f"/api/u/{uni}/visit", dict({} if fresh is None else {"fresh": fresh}, **more))

    def test_a_visit_adds_one_to_the_day_and_keeps_nothing_else(self):
        import sqlite3
        self.assertEqual([self.visit(True)[0], self.visit(False)[0], self.visit()[0], self.visit("oui")[0]], [200] * 4)
        day, n, fresh = self.stats()[1]["visits"]["days"][0]
        self.assertEqual((n, fresh, self.stats()[1]["visits"]["total"]), (4, 1, 1))  # four browsers today, one of them new
        c = sqlite3.connect(self.path)
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT * FROM visits").fetchall(), [("jussieu", day, 4, 1)])  # the whole of what is kept
        self.assertEqual(self.visit(True, uni="nulle-part")[0], 404)

    def test_each_day_and_each_university_has_its_number(self):
        self.new_uni({"name": "Nanterre"})
        for day, uni, fresh in (("2026-11-14", "jussieu", True), ("2026-11-15", "jussieu", True),
                                ("2026-11-15", "jussieu", False), ("2026-11-15", "nanterre", True)):
            self.app.tx(lambda c: self.app.visit(c, uni, {"fresh": fresh}, "1.2.3.4", day))
        self.assertEqual(self.stats()[1]["visits"], {"sum": 3, "total": 2, "days": [["2026-11-14", 1, 1], ["2026-11-15", 2, 1]]})
        self.assertEqual(self.stats("nanterre")[1]["visits"], {"sum": 1, "total": 1, "days": [["2026-11-15", 1, 1]]})

    def test_days_from_before_the_count_are_written_by_hand_and_never_lower_a_number(self):
        past = lambda *pairs: self.app.tx(lambda c: self.app.past_visits(c, "jussieu", list(pairs), "2026-11-15"))
        self.app.tx(lambda c: self.app.visit(c, "jussieu", {"fresh": True}, "1.2.3.4", "2026-11-15"))  # counted here: 1
        self.assertEqual(past("2026-11-13=1230", "2026-11-14=770", "2026-11-15=925"), 3)
        self.app.tx(lambda c: self.app.visit(c, "jussieu", {"fresh": True}, "1.2.3.4", "2026-11-15"))  # the count goes on
        got = self.stats()[1]["visits"]
        self.assertEqual(got["days"], [["2026-11-13", 1230, 0], ["2026-11-14", 770, 0], ["2026-11-15", 926, 2]])
        self.assertEqual((got["sum"], got["total"]), (2926, 2))
        self.assertEqual(past("2026-11-13=5"), 1)  # a smaller number changes nothing
        self.assertEqual(self.stats()[1]["visits"]["days"][0], ["2026-11-13", 1230, 0])
        for bad in (["2026-11-16=4"], ["13/11/2026=4"], ["2026-02-30=4"], ["2026-11-13=beaucoup"], ["2026-11-13"], []):
            with self.assertRaises(server.Err, msg=bad):
                past(*bad)
        with self.assertRaises(server.Err):
            self.app.tx(lambda c: self.app.past_visits(c, "nulle-part", ["2026-11-13=4"], "2026-11-15"))
        self.assertEqual(len(self.stats()[1]["visits"]["days"]), 3)  # a refused line writes none of the others

    def test_one_address_cannot_make_the_number_up(self):
        server.VISITS_MAX = 3
        self.addCleanup(setattr, server, "VISITS_MAX", 2000)
        self.assertEqual([self.visit(True)[0] for _ in range(5)], [200] * 5)  # it is not told
        self.assertEqual(self.stats()[1]["visits"]["days"][0][1:], [3, 3])
        self.app.tx(lambda c: self.app.visit(c, "jussieu", {}, "127.0.0.1", "2099-01-01"))  # another day: counted again
        self.assertEqual(self.stats()[1]["visits"]["days"][-1], ["2099-01-01", 1, 0])

    def test_the_classes_are_counted_by_day_type_and_place(self):
        import datetime
        ada = self.first_admin()
        for d in (dict(CLASS, type="Cours, Débat"),                                              # 13 nov. 14:00–16:00, Amphi
                  dict(CLASS, title="B", start="10:00", end="", place="amphi", type="Cours"),    # no end: no hours
                  dict(CLASS, title="C", date="2026-11-15", start="18:00", end="19:30", place="Muséum"),
                  dict(CLASS, title="D", date="2026-11-20", place="", type="Atelier")):
            self.assertEqual(self.propose(token=ada, data=d)[0], 200)
        self.propose(data=dict(CLASS, title="Attend", date="2026-11-21"))  # waiting: not a class yet
        at = datetime.datetime(2026, 11, 15, 18, 0)
        got = self.app.tx(lambda c: self.app.stats(c, "jussieu", at))
        self.assertEqual(got["today"], "2026-11-15")
        self.assertEqual((got["classes"]["past"], got["classes"]["coming"]), (3, 1))  # C begins at 18:00: it has begun
        self.assertEqual(got["classes"]["days"], [["2026-11-13", 2], ["2026-11-15", 1], ["2026-11-20", 1]])
        self.assertEqual(got["classes"]["types"], [["Cours", 2], ["Atelier", 1], ["Débat", 1]])
        self.assertEqual(got["classes"]["places"], [["Amphi", 2], ["Muséum", 1]])
        self.assertEqual(got["classes"]["hours"], 4)  # 2 h for the first, 1 h 30 for C, rounded
        self.assertEqual(got["changes"]["total"], 5)
        self.assertEqual(sum(n for _, n in got["changes"]["days"]), 5)

    def test_nothing_about_anyone_is_in_the_figures(self):
        ada = self.first_admin()
        self.propose(token=ada, data=dict(CLASS, host="Camille Dupont", contact="camille@example.org", notes="Secret"))
        self.propose(name="signal @moi", data=dict(CLASS, title="Autre"))
        seen = json.dumps(self.stats()[1], ensure_ascii=False)
        for word in ("@camille", "example.org", "Secret", "@moi"):
            self.assertNotIn(word, seen)
        self.assertEqual(self.stats("nulle-part")[0], 404)

    def test_the_admins_in_place_with_what_each_one_did(self):
        ada, bob, zoe = self.first_admin(), self.name("admin", "Bob"), self.name("admin", "Zoé")
        lea = self.name("com", "Léa")
        decide = lambda n, ok, who: self.call("POST", f"/api/u/jussieu/proposals/{n}/decide", {"ok": ok}, who)[0]
        for k in range(5):
            self.assertEqual(self.propose(data=dict(CLASS, title=f"Cours {k}"))[0], 200)  # 1 to 5, waiting
        self.assertEqual([decide(1, True, bob), decide(2, False, bob), decide(3, True, ada)], [200] * 3)
        self.assertEqual(self.propose(token=bob, data=dict(CLASS, title="Le sien"))[0], 200)  # 6: Bob's own
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/3/undo", {}, zoe)[0], 200)  # taken back: Zoé's now
        self.assertEqual(self.stats()[1]["admins"], [["Bob", 3], ["Zoé", 1]])  # 4 and 5 wait: nobody's
        self.app.tx(lambda c: c.execute("UPDATE admins SET status='gone' WHERE label='Bob'"))
        self.assertEqual(self.stats()[1]["admins"], [["Zoé", 1]])  # no longer in place: no longer named
        self.assertNotIn("Léa", json.dumps(self.stats()[1], ensure_ascii=False))
        self.new_uni({"name": "Nanterre"})
        self.assertEqual(self.stats("nanterre")[1]["admins"], [])

    def test_the_wall_is_counted_too_and_an_empty_university_has_zeros(self):
        got = self.stats()[1]
        self.assertEqual((got["classes"]["past"], got["classes"]["days"], got["visits"], got["changes"]["total"]),
                         (0, [], {"sum": 0, "total": 0, "days": []}, 0))
        self.assertEqual(got["wall"], {"annonce": 0, "lien": 0, "cr": 0, "article": 0})
        self.assertEqual(self.call("GET", "/jussieu?stats")[0], 200)  # its page is the wall's


class OpenedByAnUpdate(Base):
    """A university is opened on the command line, by who keeps the server: never from the site."""

    def main(self, *args):
        import contextlib, io, sys
        out, old = io.StringIO(), sys.argv
        sys.argv = ["server.py", "--db", self.path, *args]
        try:
            with contextlib.redirect_stdout(out):
                server.main()
        finally:
            sys.argv = old
        return out.getvalue()

    def test_new_uni_makes_it_with_its_places_and_stops(self):
        self.assertIn("/nanterre", self.main("--new-uni", "Nanterre", "Bât. A", "Pelouse"))
        self.assertEqual(self.state("nanterre")["uni"]["places"], ["Bât. A", "Pelouse"])
        self.assertEqual(self.state("nanterre")["classes"], [])
        with self.assertRaises(SystemExit) as no:  # not twice
            self.main("--new-uni", "Nanterre")
        self.assertIn("existe déjà", str(no.exception))
        self.assertEqual(len(self.call("GET", "/api/unis")[1]), 2)
        self.assertEqual(self.app.new_owner_key, self.owner)  # the owner link is the same


class NewUniversity(Base):
    """Another université populaire asks the owner for its own pages: only the owner reads the request, and erases it."""
    ASK = {"name": "Nanterre", "places": "Bât. A, Pelouse", "contact": "signal @nanterre", "note": "On occupe depuis lundi."}

    def ask(self, **over):
        return self.call("POST", "/api/asks", dict(self.ASK, **over))

    def asks(self):
        return self.call("GET", "/api/owner", token=self.owner)[1]["asks"]

    def test_a_request_reaches_the_owner_and_nobody_else(self):
        self.assertEqual(self.ask(), (200, {"ok": True}))
        self.assertEqual([{k: a[k] for k in self.ASK} for a in self.asks()], [self.ASK])
        ada = self.first_admin()
        for token in (None, ada):
            self.assertEqual(self.call("GET", "/api/owner", token=token)[0], 403)
        seen = json.dumps([self.state(), self.state(token=ada), self.call("GET", "/api/unis")[1]], ensure_ascii=False)
        self.assertNotIn("anterre", seen)  # nothing is made, and nothing of it is shown

    def test_a_name_and_a_contact_are_needed(self):
        for bad in ({"name": " "}, {"contact": ""}, {"name": "x" * 61}, {"contact": "x" * 91}, {"note": "x" * 601},
                    {"places": 3}, {"website": "http://spam"}):
            self.assertEqual(self.ask(**bad)[0], 400, bad)
        self.assertEqual(self.ask(places="", note="")[0], 200)
        self.assertEqual(len(self.asks()), 1)

    def test_its_own_server_and_the_address_it_wants(self):
        self.assertEqual(self.ask(ip="203.0.113.7")[0], 400)  # an address kept for examples: not of the internet
        for bad in ("10.0.0.1", "127.0.0.1", "8.8.8", "serveur.exemple.fr", "2001:db8::1", "8.8.8.8; rm -rf /"):
            self.assertEqual(self.ask(ip=bad)[0], 400, bad)
        self.assertEqual(self.ask(ip=" 8.8.8.8 ", sub="Paris Nanterre!")[0], 200)
        self.assertEqual(self.ask(contact="autre", ip="1.1.1.1")[0], 200)  # no name asked for: the university's own
        self.assertEqual(self.ask(contact="sans serveur", sub="")[0], 200)
        self.assertEqual([(a["sub"], a["ip"]) for a in self.asks()],
                         [("paris-nanterre", "8.8.8.8"), ("nanterre", "1.1.1.1"), ("", "")])

    def test_the_owner_lists_a_server_and_takes_it_off(self):
        link = {"name": "Nanterre", "url": "https://nanterre.univpop.fr"}
        self.assertEqual(self.call("POST", "/api/owner/links", link, self.first_admin())[0], 403)
        self.assertEqual(self.call("POST", "/api/owner/links", dict(link, url="http://x.fr"), self.owner)[0], 400)
        self.assertEqual(self.call("POST", "/api/owner/links", link, self.owner)[0], 200)
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[1]["links"], [link])
        self.assertIn(dict(link, id=""), self.call("GET", "/api/unis")[1])
        self.assertEqual(self.call("POST", "/api/owner/links", {"name": "Nanterre", "op": "remove"}, self.owner)[0], 200)
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[1]["links"], [])

    def test_twice_is_once(self):
        self.ask()
        self.ask(note="Encore nous")
        self.ask(contact="autre")
        self.assertEqual([a["contact"] for a in self.asks()], ["signal @nanterre", "autre"])

    def test_the_owner_erases_it_with_its_contact(self):
        self.ask()
        n = self.asks()[0]["id"]
        self.assertEqual(self.call("POST", f"/api/owner/asks/{n}", {}, self.first_admin())[0], 403)
        self.assertEqual(self.call("POST", f"/api/owner/asks/{n}", {}, self.owner)[0], 200)
        self.assertEqual(self.asks(), [])
        self.assertEqual(self.call("POST", f"/api/owner/asks/{n}", {}, self.owner)[0], 404)

    def test_no_more_wait_than_the_owner_can_read(self):
        server.ASKS_MAX = 2
        self.addCleanup(setattr, server, "ASKS_MAX", 100)
        self.assertEqual([self.ask(name=f"U{k}")[0] for k in range(3)], [200, 200, 429])
        self.assertEqual(len(self.asks()), 2)

    def test_its_form_has_an_address_even_with_one_university(self):
        self.assertEqual(self.call("GET", "/")[0], 302)  # the only university: straight to it
        s, body = self.call("GET", "/?nouvelle")
        self.assertEqual(s, 200)
        self.assertIn(b"askView", body)


class NewUniversitySpam(Base):
    RATE = dict(rate_max=2, rate_window=600, rate_gap=0)

    def test_requests_are_held_back_like_proposals(self):
        got = [self.call("POST", "/api/asks", {"name": f"U{k}", "contact": "@x"})[0] for k in range(3)]
        self.assertEqual(got, [200, 200, 429])


class OlderDatabase(Base):
    def test_a_database_from_before_keeps_everything(self):
        import sqlite3
        ada = self.first_admin()
        self.propose()
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        self.srv.shutdown()
        self.srv.server_close()
        c = sqlite3.connect(self.path)  # put the table back the way the first version made it
        c.executescript("ALTER TABLE unis RENAME TO old;"
                        "CREATE TABLE unis(id TEXT PRIMARY KEY, name TEXT NOT NULL, places TEXT NOT NULL);"
                        "INSERT INTO unis SELECT id,name,places FROM old; DROP TABLE old;")
        c.close()
        self.app = server.App(self.path, **self.RATE)
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        st = self.state(token=ada)
        self.assertEqual((st["uni"]["rooms"], st["uni"]["paused"]), ([], []))
        self.assertEqual((len(st["classes"]), st["admin"]["label"], self.app.new_owner_key), (1, "Ada", None))
        self.assertEqual(self.propose(data=dict(CLASS, title="Attend"))[1]["applied"], False)  # open or not, before
        self.assertEqual(self.propose(token=ada, data=dict(CLASS, title="Direct"))[1]["applied"], True)


class TypeGearRooms(Base):
    """Kind of class, indoors or outdoors, equipment asked for, and the list of rooms admins keep."""
    FULL = dict(CLASS, type="Conférence, Débat", inout="Extérieur", gear="Tableau, Feutres")

    def test_a_class_keeps_its_type_place_kind_and_equipment(self):
        self.assertEqual(self.put(data=self.FULL)[0], 200)
        c = self.state()["classes"][0]
        self.assertEqual((c["type"], c["inout"], c["gear"]), ("Conférence, Débat", "Extérieur", "Tableau, Feutres"))

    def test_these_fields_have_limits_too(self):
        for k, n in (("type", 61), ("inout", 31), ("gear", 121)):
            s, j = self.put(data=dict(CLASS, **{k: "x" * n}))
            self.assertEqual(s, 400, k)
        self.assertEqual(self.put(data=dict(CLASS, gear=["Tableau"]))[0], 400)

    def test_asking_for_equipment_is_a_change_and_can_be_undone(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        s, j = self.put(kind="edit", target=cid, data=dict(CLASS, gear="Vidéoprojecteur"))
        self.assertEqual((s, self.state()["classes"][0]["gear"]), (200, "Vidéoprojecteur"))
        self.assertEqual(self.put(kind="edit", target=cid, data=dict(CLASS, gear="Vidéoprojecteur"))[0], 400)
        self.call("POST", f"/api/u/jussieu/proposals/{j['n']}/undo", {}, ada)
        self.assertEqual(self.state()["classes"][0]["gear"], "")

    def test_classes_from_before_get_the_new_fields_empty(self):
        import sqlite3
        self.put()
        self.srv.shutdown()
        self.srv.server_close()
        c = sqlite3.connect(self.path)  # the class as an earlier version stored it
        c.execute("UPDATE classes SET data=?", (json.dumps(CLASS, ensure_ascii=False, sort_keys=True),))
        c.commit()
        c.close()
        self.app = server.App(self.path, **self.RATE)
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        c = self.state()["classes"][0]
        self.assertEqual((c["title"], c["type"], c["inout"], c["gear"]), (CLASS["title"], "", "", ""))
        self.assertEqual(self.put()[0], 409)  # still recognised as the same class
        self.assertEqual(self.put(kind="edit", target=c["id"], data=dict(CLASS))[0], 400)  # nothing changed

    def rooms(self, op, names, token=None, uni="jussieu"):
        return self.call("POST", f"/api/u/{uni}/rooms", {"op": op, "rooms": names}, token)

    def test_only_admins_add_rooms(self):
        ada = self.first_admin()
        self.assertEqual((self.state()["uni"]["rooms"], self.state()["uni"]["paused"]), ([], []))
        names = ["Atrium 249", " Atrium   251 ", "", "Atrium 249", "Amphi 25"]
        for op in ("add", "remove", "pause", "resume"):
            self.assertEqual(self.rooms(op, names)[0], 403)
            self.assertEqual(self.rooms(op, names, "wrong")[0], 403)
        s, j = self.rooms("add", names, ada)
        self.assertEqual((s, j["rooms"], j["paused"]), (200, ["Atrium 249", "Atrium 251", "Amphi 25"], []))
        self.rooms("add", ["atrium 249", "Atrium 321"], ada)  # the same room in other letters is not added twice
        self.assertEqual(self.state()["uni"]["rooms"], ["Atrium 249", "Atrium 251", "Amphi 25", "Atrium 321"])

    def test_an_admin_removes_a_room(self):
        ada = self.first_admin()
        self.rooms("add", ["Atrium 249", "Atrium 251", "Amphi 25"], ada)
        s, j = self.rooms("remove", ["atrium 251", "Never there"], ada)  # already gone: nothing to do, no error
        self.assertEqual((s, j["rooms"]), (200, ["Atrium 249", "Amphi 25"]))
        self.assertEqual(self.state()["uni"]["rooms"], ["Atrium 249", "Amphi 25"])

    def test_an_admin_pauses_and_resumes_a_room(self):
        ada = self.first_admin()
        self.rooms("add", ["Atrium 249", "Atrium 251", "Amphi 25"], ada)
        s, j = self.rooms("pause", ["Amphi 25", "atrium 249"], ada)
        self.assertEqual((s, j["rooms"], j["paused"]),
                         (200, ["Atrium 249", "Atrium 251", "Amphi 25"], ["Atrium 249", "Amphi 25"]))
        self.rooms("pause", ["Amphi 25"], ada)  # twice changes nothing
        self.assertEqual(self.state()["uni"]["paused"], ["Atrium 249", "Amphi 25"])  # everyone sees it
        self.assertEqual(self.rooms("resume", ["Atrium 249"], ada)[1]["paused"], ["Amphi 25"])
        self.assertEqual(self.rooms("pause", ["Atrium 999"], ada)[0], 404)  # not on the list
        self.assertEqual(self.rooms("remove", ["Amphi 25"], ada)[1]["paused"], [])  # removed: no longer paused
        self.rooms("add", ["Amphi 25"], ada)
        self.assertEqual(self.state()["uni"]["paused"], [])  # and it comes back usable

    def test_pausing_a_room_leaves_its_classes_alone(self):
        ada = self.first_admin()
        self.put(data=dict(CLASS, place="Atrium", room="249"))
        self.rooms("add", ["Atrium 249"], ada)
        self.rooms("pause", ["Atrium 249"], ada)
        self.assertEqual([c["room"] for c in self.state()["classes"]], ["249"])
        self.rooms("remove", ["Atrium 249"], ada)
        self.assertEqual([c["room"] for c in self.state()["classes"]], ["249"])

    def test_some_rooms_are_permanence_rooms(self):
        ada = self.first_admin()
        self.rooms("add", ["Atrium 249", "Atrium Tutorat 253", "Atrium Tutorat 325"], ada)
        self.assertEqual(self.state()["uni"]["perms"], [])
        for token in (None, "wrong", self.owner):
            self.assertEqual(self.rooms("perm", ["Atrium Tutorat 253"], token)[0], 403)
        self.assertEqual(self.rooms("perm", ["atrium tutorat 325"], ada)[1]["perms"], ["Atrium Tutorat 325"])
        self.rooms("perm", ["Atrium Tutorat 253"], ada)
        self.rooms("perm", ["Atrium Tutorat 253"], ada)  # twice changes nothing
        self.assertEqual(self.state()["uni"]["perms"], ["Atrium Tutorat 253", "Atrium Tutorat 325"])  # in the list's order
        self.assertEqual(self.rooms("perm", ["Atrium 999"], ada)[0], 404)  # not on the list
        self.assertEqual(self.rooms("pause", ["Atrium Tutorat 253"], ada)[1]["perms"], ["Atrium Tutorat 253", "Atrium Tutorat 325"])
        self.assertEqual(self.rooms("unperm", ["Atrium Tutorat 253"], ada)[1]["perms"], ["Atrium Tutorat 325"])
        self.assertEqual(self.rooms("remove", ["Atrium Tutorat 325"], ada)[1]["perms"], [])  # the room is gone
        self.assertEqual(self.state()["uni"]["perms"], [])

    def test_the_permanence_rooms_follow_their_place(self):
        ada = self.first_admin()
        self.rooms("add", ["Atrium 249", "Atrium Tutorat 253", "Amphi 25"], ada)
        self.rooms("perm", ["Atrium Tutorat 253", "Amphi 25"], ada)
        s, j = self.call("POST", "/api/u/jussieu/places", {"op": "rename", "place": "Atrium", "to": "Hall"}, ada)
        self.assertEqual((s, j["perms"]), (200, ["Hall Tutorat 253", "Amphi 25"]))
        self.assertEqual(self.call("POST", "/api/u/jussieu/places", {"op": "remove", "place": "Hall"}, ada)[1]["perms"], ["Amphi 25"])
        self.assertEqual(self.state()["uni"]["perms"], ["Amphi 25"])

    def test_making_a_room_a_permanence_room_changes_no_class(self):
        ada = self.first_admin()
        self.rooms("add", ["Atrium Tutorat 253"], ada)
        self.put(data=dict(CLASS, date="2099-01-05", title="Permanence SIG", place="Atrium", room="Tutorat 253", type="Tutorat"))
        before, wall = self.state()["classes"], self.wall()["classes"]
        self.rooms("perm", ["Atrium Tutorat 253"], ada)
        self.assertEqual((self.state()["classes"], self.wall()["classes"]), (before, wall))
        self.assertEqual(len(wall), 1)

    def test_a_database_from_before_the_permanence(self):
        ada = self.first_admin()
        self.propose()
        self.srv.shutdown()
        self.srv.server_close()
        c = sqlite3.connect(self.path)
        c.executescript("ALTER TABLE unis DROP COLUMN perms; ALTER TABLE proposals DROP COLUMN orig;")
        c.close()
        self.app = server.App(self.path, **self.RATE)
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        st = self.state()
        self.assertEqual((st["uni"]["perms"], st["proposals"][0]["edited"]), ([], False))
        self.rooms("add", ["Atrium 249"], ada)
        self.assertEqual(self.rooms("perm", ["Atrium 249"], ada)[1]["perms"], ["Atrium 249"])
        self.assertEqual(self.call("POST", "/api/u/jussieu/proposals/1/decide",
                                   {"ok": True, "data": dict(CLASS, room="9")}, ada)[0], 200)
        self.assertTrue(self.state()["proposals"][0]["edited"])

    def test_a_bad_room_action_changes_nothing(self):
        ada = self.first_admin()
        self.rooms("add", ["Atrium 249"], ada)
        for op, bad in (("add", "Atrium 251"), ("add", [1]), ("add", ["x" * 61]), ("add", ["a"] * 81), ("add", None),
                        ("add", []), ("add", [" "]), ("replace", ["Atrium 251"]), (None, ["Atrium 251"]),
                        ("add", [f"Salle {i}" for i in range(80)])):  # 81 with the one already there
            self.assertEqual(self.rooms(op, bad, ada)[0], 400, (op, bad))
        self.assertEqual(self.call("POST", "/api/u/jussieu/rooms", {"rooms": ["Atrium 251"]}, ada)[0], 400)
        self.assertEqual(self.state()["uni"]["rooms"], ["Atrium 249"])

    def test_rooms_belong_to_one_university(self):
        ada = self.first_admin()
        self.new_uni({"name": "Nanterre", "places": []})
        self.assertEqual(self.rooms("add", ["Hall"], ada, "nanterre")[0], 403)
        self.rooms("add", ["Atrium 249"], ada)
        self.rooms("pause", ["Atrium 249"], ada)
        self.assertEqual((self.state("nanterre")["uni"]["rooms"], self.state("nanterre")["uni"]["paused"]), ([], []))


class Restart(Base):
    def test_everything_is_kept_after_a_restart(self):
        ada = self.first_admin()
        self.propose(name="@camille")
        self.call("POST", "/api/u/jussieu/proposals/1/decide", {"ok": True}, ada)
        self.srv.shutdown()
        self.srv.server_close()
        self.app = server.App(self.path, **self.RATE)
        self.srv = server.make_server(self.app, "127.0.0.1", 0, quiet=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        st = self.state(token=ada)
        self.assertEqual((len(st["classes"]), st["proposals"][0]["name"], st["admin"]["label"]), (1, "@camille", "Ada"))


class ManyAtOnce(Base):
    def test_forty_simultaneous_proposals_get_forty_different_numbers(self):
        out = []

        def one(i):
            out.append(self.propose(data=dict(CLASS, title=f"Cours {i}"))[1]["n"])

        threads = [threading.Thread(target=one, args=(i,)) for i in range(40)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(out), list(range(1, 41)))


class Counts(Base):
    """An admin writes how many people were at a class."""

    def count(self, cid, n, token, uni="jussieu"):
        return self.call("POST", f"/api/u/{uni}/classes/{cid}/count", {"n": n}, token)

    def test_an_admin_writes_corrects_and_takes_back_the_number(self):
        ada, cy = self.first_admin(), self.name("com", "Cy")
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.assertEqual(self.state()["counts"], {})
        for token in (None, "wrong", cy, self.owner):
            self.assertEqual(self.count(cid, 12, token)[0], 403)
        for bad in (-1, 5001, "12", 1.5, True, [3]):
            self.assertEqual(self.count(cid, bad, ada)[0], 400, bad)
        self.assertEqual(self.count(cid + 1, 12, ada)[0], 404)
        self.assertEqual(self.count(cid, 23, ada)[0], 200)
        self.assertEqual(self.state()["counts"], {str(cid): 23})  # everyone reads it
        self.count(cid, 0, ada)
        self.assertEqual(self.state()["counts"], {str(cid): 0})
        self.count(cid, None, ada)
        self.assertEqual(self.state()["counts"], {})
        n = len(self.state()["proposals"])
        self.count(cid, 7, ada)
        self.assertEqual((len(self.state()["proposals"]), self.state()["classes"][0]["title"]), (n, CLASS["title"]))

    def test_the_number_follows_the_class(self):
        ada = self.first_admin()
        self.put()
        cid = self.state()["classes"][0]["id"]
        self.count(cid, 30, ada)
        s, j = self.propose(token=ada, kind="del", target=cid)
        self.assertEqual(self.state()["counts"], {})  # the class is gone: its number is not shown
        self.call("POST", f"/api/u/jussieu/proposals/{j['n']}/undo", {}, ada)
        self.assertEqual(self.state()["counts"], {str(cid): 30})  # it comes back with the class
        self.new_uni({"name": "Nanterre"})
        nan = self.first_admin("nanterre", "Nour")
        self.assertEqual(self.count(cid, 5, nan, "nanterre")[0], 404)
        self.assertEqual(self.state("nanterre")["counts"], {})


class Retours(Base):
    """An admin or a com writes what should change on the site; their university's members and the owner read it."""

    def send(self, text, token, uni="jussieu"):
        return self.call("POST", f"/api/u/{uni}/retours", {"text": text}, token)

    def test_admins_and_coms_write_and_read_them_and_the_owner_erases(self):
        ada, cy = self.first_admin(), self.name("com", "Cy")
        for token in (None, "wrong", self.owner):
            self.assertEqual(self.send("Un bouton", token)[0], 403)
        self.assertEqual(self.send("  ", ada)[0], 400)
        self.assertEqual(self.send("x" * 1001, ada)[0], 400)
        self.assertEqual(self.send("Un forum", ada)[0], 200)
        self.send("Un forum", ada)  # twice: once
        self.assertEqual(self.send("Plus de couleurs", cy)[0], 200)
        self.assertNotIn("retours", self.state())
        self.assertNotIn("retours", self.wall())
        got = self.wall(cy)["retours"]
        self.assertEqual([(r["by"], r["text"], r["done"]) for r in got], [("Ada", "Un forum", False), ("Cy", "Plus de couleurs", False)])
        self.assertEqual(len(self.state(token=ada)["retours"]), 2)
        s, o = self.call("GET", "/api/owner", token=self.owner)
        self.assertEqual([(r["uni"], r["by"], r["role"], r["text"]) for r in o["retours"]],
                         [("jussieu", "Ada", "admin", "Un forum"), ("jussieu", "Cy", "com", "Plus de couleurs")])
        rid = o["retours"][0]["id"]
        act = lambda op, token=None: self.call("POST", f"/api/owner/retours/{rid}", {"op": op}, token or self.owner)[0]
        self.assertEqual((act("done", ada), act("done", cy), act("strike")), (403, 403, 400))
        self.assertEqual(act("done"), 200)  # done: the line stays, struck through
        self.assertEqual([(r["text"], r["done"]) for r in self.state(token=ada)["retours"]],
                         [("Un forum", True), ("Plus de couleurs", False)])
        self.assertEqual(act("undo"), 200)
        self.assertFalse(self.state(token=ada)["retours"][0]["done"])
        self.assertEqual((act("erase"), act("erase"), act("done")), (200, 404, 404))
        self.assertEqual([r["text"] for r in self.state(token=ada)["retours"]], ["Plus de couleurs"])

    def test_they_stay_in_their_university(self):
        ada = self.first_admin()
        self.new_uni({"name": "Nanterre"})
        nan = self.first_admin("nanterre", "Nour")
        self.send("Pour Jussieu", ada)
        self.assertEqual(self.send("Ailleurs", ada, "nanterre")[0], 403)
        self.assertEqual(self.state("nanterre", nan)["retours"], [])


if __name__ == "__main__":
    unittest.main()


class Contacts(Base):
    """The contact of a class is for the admins: the server sends it to nobody else."""

    def setUp(self):
        super().setUp()
        self.ada = self.first_admin()
        s, j = self.propose(token=self.ada, data=dict(CLASS, contact="ada@example.org"))
        self.assertEqual(s, 200, j)
        self.cid = self.state(token=self.ada)["classes"][0]["id"]

    def accept(self, n):
        s, j = self.call("POST", f"/api/u/jussieu/proposals/{n}/decide", {"ok": True}, self.ada)
        self.assertEqual(s, 200, j)

    def test_only_admins_read_a_contact(self):
        self.assertEqual(self.state()["classes"][0]["contact"], "")
        self.assertEqual(self.state(token=self.ada)["classes"][0]["contact"], "ada@example.org")
        com = self.name("com", "Léa")  # a com keeps the wall, not the calendar: no contacts
        self.assertEqual(self.state(token=com)["classes"][0]["contact"], "")

    def test_the_history_hides_it_too(self):
        s, j = self.propose(kind="edit", target=self.cid, data=dict(CLASS, title="Autre", contact="new@example.org"))
        self.assertEqual(s, 200, j)
        for p in self.state()["proposals"]:
            for d in (p["data"], p["was"]):
                self.assertEqual((d or {}).get("contact", ""), "")
        seen = [p["data"]["contact"] for p in self.state(token=self.ada)["proposals"]]
        self.assertEqual(seen, ["ada@example.org", "new@example.org"])

    def test_an_edit_by_someone_who_cannot_see_it_keeps_it(self):
        s, j = self.propose(kind="edit", target=self.cid, data=dict(CLASS, title="Nouveau titre", contact=""))
        self.assertEqual(s, 200, j)
        self.accept(j["n"])
        c = self.state(token=self.ada)["classes"][0]
        self.assertEqual((c["title"], c["contact"]), ("Nouveau titre", "ada@example.org"))

    def test_nothing_else_changed_is_still_nothing(self):
        s, j = self.propose(kind="edit", target=self.cid, data=dict(CLASS, contact=""))
        self.assertEqual(s, 400, j)

    def test_an_admin_removes_it(self):
        s, j = self.propose(token=self.ada, kind="edit", target=self.cid, data=dict(CLASS, contact=""))
        self.assertEqual(s, 200, j)
        self.assertEqual(self.state(token=self.ada)["classes"][0]["contact"], "")


class SearchEngines(Base):
    def test_they_may_list_the_pages_but_not_read_the_classes(self):
        s, body = self.call("GET", "/robots.txt")
        self.assertEqual((s, body), (200, b"User-agent: *\nDisallow: /api/u/*/state\n"))
