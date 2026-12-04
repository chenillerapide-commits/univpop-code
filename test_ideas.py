"""Tests for the box of ideas and the public contact of a university in server.py. Run:  python3 -m unittest -v

Anyone proposes a subject; an admin accepts it; anyone says they would come. Admins set where to write to the university.
"""
import sqlite3

import server
from test_wall import Base

U = "/api/u/jussieu/ideas"


class Ideas(Base):
    def setUp(self):
        super().setUp()
        self.app.rate_max, self.app.rate_gap = 50, 0
        self.adm = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Ada", "role": "admin"}, self.owner)[1]["token"]
        self.com = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Colin", "role": "com"}, self.owner)[1]["token"]

    def online(self, token=None):
        return self.call("GET", U, token=token)[1]

    def propose(self, t="Histoire de la Commune", token=None):
        return self.call("POST", U, {"text": t}, token)

    def test_a_subject_waits_for_an_admin_then_is_online(self):
        s, j = self.propose()
        self.assertEqual((s, j), (200, {"online": False}))
        self.assertEqual(self.online(), {"ideas": []})
        self.assertNotIn("waiting", self.online(self.com))  # the coms keep the wall
        w = self.online(self.adm)["waiting"]
        self.assertEqual([i["text"] for i in w], ["Histoire de la Commune"])
        self.assertEqual(self.call("GET", "/api/u/jussieu/state", token=self.adm)[1]["ideas"], 1)
        self.assertEqual(self.call("GET", "/api/u/jussieu/wall", token=self.com)[1]["ideas"], 0)
        d = f"{U}/{w[0]['id']}/decide"
        for tok in (None, self.com):
            self.assertEqual(self.call("POST", d, {"accept": True}, tok)[0], 403)
        self.assertEqual(self.call("POST", d, {}, self.adm)[0], 400)
        self.assertEqual(self.call("POST", d, {"accept": True}, self.adm)[0], 200)
        self.assertEqual(self.call("POST", d, {"accept": True}, self.adm)[0], 409)
        self.assertEqual([(i["text"], i["votes"]) for i in self.online()["ideas"]], [("Histoire de la Commune", 0)])
        self.assertEqual(self.online(self.adm)["waiting"], [])
        self.assertEqual(self.call("POST", d, {"accept": False}, self.adm)[0], 200)  # given, or out of place: erased
        self.assertEqual(self.online(), {"ideas": []})
        self.assertEqual(self.call("POST", d, {"accept": False}, self.adm)[0], 404)

    def test_what_is_refused(self):
        self.assertEqual(self.propose("  ")[0], 400)
        self.assertEqual(self.propose("ab")[0], 400)
        self.assertEqual(self.propose("x" * 141)[0], 400)
        self.assertEqual(self.propose(7)[0], 400)
        self.assertEqual(self.propose("Écrivez-moi : a.b@exemple.org")[0], 400)  # never a contact
        self.assertEqual(self.propose("Appelez le 06 12 34 56 78")[0], 400)
        self.assertEqual(self.call("POST", U, {"text": "Un sujet", "website": "spam"})[0], 400)
        self.assertEqual(self.propose("Deux   lignes\nen une")[0], 200)
        self.assertEqual(self.online(self.adm)["waiting"][0]["text"], "Deux lignes en une")
        self.assertEqual(self.propose("deux lignes EN une")[0], 409)  # the same, typed another way
        self.assertEqual(self.call("POST", "/api/u/nulle-part/ideas", {"text": "Un sujet"})[0], 404)

    def test_an_admin_s_own_is_online_at_once(self):
        self.assertEqual(self.propose(token=self.adm)[1], {"online": True})
        self.assertEqual(len(self.online()["ideas"]), 1)
        self.assertEqual(self.propose("Autre", self.com)[1], {"online": False})

    def test_no_more_than_so_many_wait(self):
        for k in range(server.IDEAS_WAIT):
            self.assertEqual(self.propose(f"Sujet {k}")[0], 200)
        self.assertEqual(self.propose("Un de trop")[0], 429)
        self.assertEqual(self.propose("Un de trop", self.adm)[0], 200)  # an admin's goes through

    def test_votes_are_a_number_and_the_most_asked_come_first(self):
        self.propose("Premier", self.adm)
        self.propose("Second", self.adm)
        a, b = sorted(i["id"] for i in self.online()["ideas"])
        self.propose("En attente")
        w = self.online(self.adm)["waiting"][0]["id"]
        self.assertEqual(self.call("POST", f"{U}/{w}/vote", {})[0], 404)  # not online: nothing to vote for
        self.assertEqual(self.call("POST", f"{U}/999/vote", {})[0], 404)
        for _ in range(3):
            self.assertEqual(self.call("POST", f"{U}/{a}/vote", {})[0], 200)
        self.assertEqual(self.call("POST", f"{U}/{b}/vote", {})[0], 200)
        self.assertEqual([(i["text"], i["votes"]) for i in self.online()["ideas"]], [("Premier", 3), ("Second", 1)])
        c = sqlite3.connect(self.path)
        self.assertEqual([r[1] for r in c.execute("PRAGMA table_info(ideas)")], ["id", "uni", "ts", "text", "status", "votes"])
        c.close()

    def test_one_address_gives_one_idea_so_many_votes_a_day(self):
        self.propose("Premier", self.adm)
        i = self.online()["ideas"][0]["id"]

        def vote(ip, day):
            try:
                return self.app.tx(lambda c: self.app.idea_vote(c, "jussieu", i, ip, day))["ok"]
            except server.Err as e:
                return e.status
        for _ in range(server.IDEA_VOTES):
            self.assertIs(vote("9.8.7.6", "2026-01-01"), True)
        self.assertEqual(vote("9.8.7.6", "2026-01-01"), 429)
        self.assertIs(vote("9.8.7.7", "2026-01-01"), True)  # another address
        self.assertIs(vote("9.8.7.6", "2026-01-02"), True)  # another day
        self.assertEqual(self.online()["ideas"][0]["votes"], server.IDEA_VOTES + 2)

    def test_the_ideas_of_one_university_are_not_another_s(self):
        self.app.tx(lambda c: self.app.new_uni(c, "Nanterre", ["Bât. A"]))
        self.propose("Premier", self.adm)
        i = self.online()["ideas"][0]["id"]
        self.assertEqual(self.call("GET", "/api/u/nanterre/ideas")[1], {"ideas": []})
        self.assertEqual(self.call("POST", f"/api/u/nanterre/ideas/{i}/vote", {})[0], 404)


class Contact(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Ada", "role": "admin"}, self.owner)[1]["token"]
        self.com = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Colin", "role": "com"}, self.owner)[1]["token"]

    def shown(self):
        return (self.call("GET", "/api/u/jussieu/state")[1]["uni"]["contact"],
                self.call("GET", "/api/u/jussieu/wall")[1]["uni"]["contact"])

    def test_admins_set_where_to_write_and_everyone_reads_it(self):
        P = "/api/u/jussieu/contact"
        self.assertEqual(self.shown(), ("", ""))
        for tok in (None, self.com):
            self.assertEqual(self.call("POST", P, {"contact": "nous@exemple.org"}, tok)[0], 403)
        for ok in ("nous@exemple.org", "@univpop sur Instagram", "t.me/univpop"):
            self.assertEqual(self.call("POST", P, {"contact": ok}, self.adm)[0], 200, ok)
            self.assertEqual(self.shown(), (ok, ok))
        for bad in ("06 12 34 56 78", "nous@exemple.org ou 0612345678", "venez nous voir", 7, "x" * 121):
            self.assertEqual(self.call("POST", P, {"contact": bad}, self.adm)[0], 400, bad)
        self.assertEqual(self.shown(), ("t.me/univpop", "t.me/univpop"))
        self.assertEqual(self.call("POST", P, {"contact": ""}, self.adm)[0], 200)  # emptied: nothing is shown
        self.assertEqual(self.shown(), ("", ""))

    def test_a_database_from_before_keeps_the_address_its_pages_showed(self):
        c = sqlite3.connect(self.path)
        c.executescript("ALTER TABLE unis DROP COLUMN contact; INSERT INTO unis(id,name,places) VALUES('autre','Autre','[]')")
        c.commit()
        c.close()
        app = server.App(self.path)
        got = dict(app.tx(lambda c: [(r["id"], r["contact"]) for r in c.execute("SELECT id,contact FROM unis")]))
        self.assertEqual((bool(got["jussieu"]), got["autre"]), (True, ""))
