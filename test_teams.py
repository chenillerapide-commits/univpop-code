"""Tests for the working groups (groupes de travail, « teams ») in server.py. Run:  python3 -m unittest -v

Anyone proposes a group and gets its link once; an admin accepts it; the link then changes it.
"""
import sqlite3

import server
from test_wall import Base

G = {"title": "Cantine", "body": "On cuisine pour tout le monde, midi et soir.", "contact": "@cantine sur Signal",
     "seek": "Des casseroles", "docs": "", "state": "ouvert"}
U = "/api/u/jussieu/teams"


class Teams(Base):
    def setUp(self):
        super().setUp()
        self.app.rate_max = 50
        s, j = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Ada", "role": "admin"}, self.owner)
        self.adm = j["token"]
        s, j = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Colin", "role": "com"}, self.owner)
        self.com = j["token"]

    def propose(self, token=None, **more):
        s, j = self.call("POST", U, {"data": {**G, **more}}, token)
        self.assertEqual(s, 200, j)
        return j

    def online(self, token=None):
        return self.call("GET", U, token=token)[1]

    def test_a_proposed_group_waits_for_an_admin(self):
        j = self.propose()
        self.assertFalse(j["online"])
        self.assertEqual(self.online()["teams"], [])
        self.assertNotIn("waiting", self.online())
        self.assertNotIn("waiting", self.online(self.com))  # the coms keep the wall, not the groups
        w = self.online(self.adm)["waiting"]
        self.assertEqual([t["title"] for t in w], ["Cantine"])
        self.assertEqual(self.call("GET", "/api/u/jussieu/state", token=self.adm)[1]["teams"], 1)
        self.assertEqual(self.call("GET", "/api/u/jussieu/wall", token=self.com)[1]["teams"], 0)

    def test_accepted_it_is_online_with_all_it_says(self):
        j = self.propose(docs="pad.example.org/cantine")
        for tok in (None, self.com):
            self.assertEqual(self.call("POST", f"{U}/{j['id']}/decide", {"accept": True}, tok)[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/decide", {}, self.adm)[0], 400)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/decide", {"accept": True}, self.adm)[0], 200)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/decide", {"accept": False}, self.adm)[0], 409)
        t = self.online()["teams"][0]
        self.assertEqual({k: t[k] for k in G}, {**G, "docs": "https://pad.example.org/cantine"})
        self.assertEqual(self.online(self.adm)["waiting"], [])
        self.assertNotIn("key", t)

    def test_refused_nothing_is_kept(self):
        j = self.propose()
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/decide", {"accept": False}, self.adm)[0], 200)
        self.assertEqual(self.online(self.adm), {**self.online(self.adm), "teams": [], "waiting": []})
        self.assertEqual(self.call("POST", f"{U}/mine", {"keys": [j["key"]]})[1], {"teams": [None]})
        c = sqlite3.connect(self.path)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM teams").fetchone()[0], 0)
        c.close()

    def test_its_link_changes_it_at_once(self):
        j = self.propose()
        mine = self.call("POST", f"{U}/mine", {"keys": ["nothing-of-the-kind", j["key"]]})[1]["teams"]
        self.assertEqual((mine[0], mine[1]["status"], mine[1]["id"]), (None, "p", j["id"]))
        new = {**G, "seek": "Des bras pour la plonge", "state": "complet"}
        for body in ({"data": new}, {"data": new, "key": "x" * 32}, {"data": new, "key": ""}, {"data": new, "key": 7}):
            self.assertEqual(self.call("POST", f"{U}/{j['id']}", body)[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}", {"data": new}, self.com)[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}", {"data": new, "key": j["key"]})[0], 200)
        self.assertEqual(self.online(), {**self.online(), "teams": []})  # changed while it waits: still waiting
        self.call("POST", f"{U}/{j['id']}/decide", {"accept": True}, self.adm)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}", {"data": {**new, "state": "termine"}, "key": j["key"]})[0], 200)
        t = self.online()["teams"][0]
        self.assertEqual((t["seek"], t["state"]), ("Des bras pour la plonge", "termine"))
        s, e = self.call("POST", f"{U}/{j['id']}", {"data": {**new, "state": "termine"}, "key": j["key"]})
        self.assertEqual((s, e["error"]), (400, "Rien n’a changé"))

    def test_an_admin_changes_and_removes_any_group(self):
        j = self.propose()
        self.call("POST", f"{U}/{j['id']}/decide", {"accept": True}, self.adm)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}", {"data": {**G, "seek": ""}}, self.adm)[0], 200)
        self.assertEqual(self.online()["teams"][0]["seek"], "")
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/delete", {}, self.com)[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/delete", {})[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/delete", {}, self.adm)[0], 200)
        self.assertEqual(self.online()["teams"], [])
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/delete", {}, self.adm)[0], 404)

    def test_the_group_removes_itself(self):
        j = self.propose()
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/delete", {"key": j["key"]})[0], 200)
        self.assertEqual(self.online(self.adm)["waiting"], [])

    def test_an_admins_own_group_is_online_at_once(self):
        j = self.propose(self.adm)
        self.assertTrue(j["online"] and j["key"])
        self.assertEqual(len(self.online()["teams"]), 1)
        self.assertFalse(self.propose(self.com, title="Autre")["online"])  # a com proposes like anyone

    def test_a_lost_link_is_replaced_by_an_admin(self):
        j = self.propose()
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/key", {})[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}/key", {"key": j["key"]})[0], 403)  # not with the link itself
        s, k = self.call("POST", f"{U}/{j['id']}/key", {}, self.adm)
        self.assertEqual(s, 200)
        self.assertNotEqual(k["key"], j["key"])
        new = {**G, "seek": ""}
        self.assertEqual(self.call("POST", f"{U}/{j['id']}", {"data": new, "key": j["key"]})[0], 403)
        self.assertEqual(self.call("POST", f"{U}/{j['id']}", {"data": new, "key": k["key"]})[0], 200)
        self.assertEqual(self.call("POST", f"{U}/999/key", {}, self.adm)[0], 404)

    def test_only_the_hash_of_a_link_is_stored(self):
        j = self.propose()
        c = sqlite3.connect(self.path)
        rows = c.execute("SELECT key FROM teams").fetchall()
        c.close()
        self.assertEqual(rows, [(server.sha(j["key"]),)])

    def test_what_is_required_and_what_is_refused(self):
        for k, msg in (("title", "Il manque le nom du groupe"), ("body", "Il manque la description"),
                       ("contact", "Il manque un contact")):
            s, e = self.call("POST", U, {"data": {**G, k: "  "}})
            self.assertEqual((s, e["error"]), (400, msg))
        for bad in ({"state": "secret"}, {"docs": "javascript:alert(1)"}, {"title": "x" * 201}, {"body": "x" * 1501},
                    {"contact": 5}):
            self.assertEqual(self.call("POST", U, {"data": {**G, **bad}})[0], 400, bad)
        self.assertEqual(self.call("POST", U, {"data": "Cantine"})[0], 400)
        self.assertEqual(self.call("POST", U, {"data": G, "website": "http://spam"})[0], 400)
        self.assertEqual(self.call("POST", "/api/u/nulle-part/teams", {"data": G})[0], 404)
        j = self.propose(title="  Un   très\nlong titre ", state="", unknown="x", meet="Lundi 14h")
        t = self.online(self.adm)["waiting"][0]
        self.assertEqual((t["title"], t["state"]), ("Un très long titre", "ouvert"))
        self.assertNotIn("unknown", t)
        self.assertNotIn("meet", t)  # no meeting line: that is said once someone is in
        self.assertTrue(j["key"])

    def test_the_same_name_twice_is_refused(self):
        self.propose()
        s, e = self.call("POST", U, {"data": {**G, "title": "CANTINE"}})
        self.assertEqual((s, e["error"]), (409, "Ce groupe existe déjà"))

    def test_a_flood_of_proposals_is_held(self):
        self.app.rate_max = 2
        self.propose(title="Un")
        self.propose(title="Deux")
        self.assertEqual(self.call("POST", U, {"data": {**G, "title": "Trois"}})[0], 429)
        self.propose(self.adm, title="Quatre")  # an admin is not slowed down
        self.app.rate_max = 500
        server.TEAMS_WAIT, was = 3, server.TEAMS_WAIT
        try:
            self.propose(title="Trois")
            s, e = self.call("POST", U, {"data": {**G, "title": "Cinq"}})
            self.assertEqual((s, e["error"]), (429, "Trop de groupes en attente, réessayez plus tard"))
        finally:
            server.TEAMS_WAIT = was

    def test_my_links_are_asked_politely(self):
        for bad in ({}, {"keys": "abc"}, {"keys": [1]}, {"keys": ["k"] * 31}, {"keys": ["k" * 80]}):
            self.assertEqual(self.call("POST", f"{U}/mine", bad)[0], 400, bad)
        self.assertEqual(self.call("POST", f"{U}/mine", {"keys": []})[1], {"teams": []})

    def test_each_university_has_its_own(self):
        self.app.tx(lambda c: self.app.new_uni(c, "Nanterre"))
        j = self.propose()
        self.call("POST", f"{U}/{j['id']}/decide", {"accept": True}, self.adm)
        self.assertEqual(self.call("GET", "/api/u/nanterre/teams")[1]["teams"], [])
        self.assertEqual(self.call("POST", "/api/u/nanterre/teams/mine", {"keys": [j["key"]]})[1], {"teams": [None]})
        self.assertEqual(self.call("POST", f"/api/u/nanterre/teams/{j['id']}", {"data": G, "key": j["key"]})[0], 404)
        self.assertEqual(self.call("POST", f"/api/u/nanterre/teams/{j['id']}/delete", {"key": j["key"]})[0], 404)

    def test_a_fresh_answer_can_be_asked_for(self):
        """Just after a change the pages add ?_=… to what they ask: an address the web server has no copy of."""
        j = self.propose(self.adm)
        for path in (f"{U}?_=1794811147728", "/api/u/jussieu/state?_=1", "/api/u/jussieu/wall?_=1",
                     "/api/u/jussieu/search?q=cantine&_=1", "/api/unis?_=1"):
            self.assertEqual(self.call("GET", path)[0], 200, path)
        self.assertEqual(self.call("GET", f"{U}?_=1")[1]["teams"][0]["id"], j["id"])

    def test_the_page_of_the_groups_is_served(self):
        s, page = self.call("GET", "/jussieu?groupes")
        self.assertEqual(s, 200)
        self.assertIn(b"Proposer un groupe", page)
