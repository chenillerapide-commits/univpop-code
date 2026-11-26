"""Tests for the assemblies in server.py (CONSTITUTION.md, articles 3 and 6). Run:  python3 -m unittest -v

Each university has its own assembly, its own constitution, and nothing crosses from one to another. Its
constituants have their own link; its admins and its coms vote on who comes in and who goes out with theirs.
"""
import sqlite3

import server
import test_server


class Base(test_server.Base):
    def const(self, label, want=200, uni="jussieu"):
        """The owner types in one of the first six constituants of a university; returns their link token."""
        s, j = self.call("POST", f"/api/owner/unis/{uni}/assembly", {"label": label}, self.owner)
        self.assertEqual(s, want, j)
        return j.get("token")

    def six(self, uni="jussieu"):
        return [self.const(f"C{n}", uni=uni) for n in range(1, 7)]

    def asm(self, token=None, uni="jussieu"):
        s, j = self.call("GET", f"/api/u/{uni}/assembly", token=token)
        self.assertEqual(s, 200, j)
        return j

    def act(self, token, want=200, uni="jussieu", **body):
        if body.get("kind") == "text":
            body.setdefault("article", 1)  # a text is about one article: the first, unless the test says which
        s, j = self.call("POST", f"/api/u/{uni}/assembly/acts", body, token)
        self.assertEqual(s, want, j)
        return j

    def cvote(self, token, aid, yes=True, want=200, uni="jussieu"):
        """A constituant votes."""
        s, j = self.call("POST", f"/api/u/{uni}/assembly/acts/{aid}/vote", {"yes": yes}, token)
        self.assertEqual(s, want, j)
        return j.get("status", j.get("error"))

    def mvote(self, token, aid, yes=True, want=200, uni="jussieu"):
        """An admin or a com votes, with their own link."""
        s, j = self.call("POST", f"/api/u/{uni}/assembly/{aid}/vote", {"yes": yes}, token)
        self.assertEqual(s, want, j)
        return j.get("status", j.get("error"))

    def out(self, token, target, want=200, uni="jussieu"):
        """An admin or a com asks for a constituant to leave."""
        s, j = self.call("POST", f"/api/u/{uni}/assembly", {"target": target}, token)
        self.assertEqual(s, want, j)
        return j

    def ajoin(self, code, want=200, uni="jussieu"):
        s, j = self.call("POST", f"/api/u/{uni}/assembly/join", {"code": code})
        self.assertEqual(s, want, j)
        return j.get("token")

    def one(self, token, aid):
        return next(a for a in self.asm(token)["acts"] if a["id"] == aid)

    def enter(self, cs, admin, com, label, use=True):
        """The whole way in, with one admin and one com: the assembly proposes, both kinds accept."""
        j = self.act(cs[0], kind="add", label=label)
        for t in cs[1:]:
            if self.one(cs[0], j["id"])["stage"]:
                break
            self.cvote(t, j["id"])
        self.mvote(admin, j["id"])
        self.assertEqual(self.mvote(com, j["id"]), "passed")
        return self.ajoin(j["code"]) if use else j["code"]

    def sql(self, q, *args):
        con = sqlite3.connect(self.path)
        try:
            rows = con.execute(q, args).fetchall()
            con.commit()
            return rows
        finally:
            con.close()


class Counting(Base):
    def test_three_quarters_rounded_up_for_a_text(self):
        self.assertEqual([server.asm_needed("text", "const", n) for n in range(6, 13)], [5, 6, 6, 7, 8, 9, 9])

    def test_the_majority_to_propose_someone(self):
        self.assertEqual([server.asm_needed("add", "const", n) for n in range(6, 13)], [4, 4, 5, 5, 6, 6, 7])

    def test_under_six_the_assembly_decides_nothing(self):
        for n in range(6):
            self.assertIsNone(server.asm_needed("text", "const", n))
            self.assertIsNone(server.asm_needed("add", "const", n))

    def test_admins_and_coms_decide_at_the_majority(self):
        for body in ("admin", "com"):
            self.assertEqual([server.asm_needed("add", body, n) for n in (1, 2, 3, 4, 5, 10)], [1, 2, 2, 3, 3, 6])

    def test_who_votes_on_what(self):
        self.assertEqual(server.asm_bodies("text", 0), ("const",))
        self.assertEqual(server.asm_bodies("add", 0), ("const",))
        self.assertEqual(server.asm_bodies("add", 1), ("admin", "com"))
        self.assertEqual(server.asm_bodies("revoke", 0), ("admin", "com"))


class FirstSix(Base):
    def owner_sees(self, k=0):
        return self.call("GET", "/api/owner", token=self.owner)[1]["unis"][k]

    def test_six_are_typed_in_and_no_more(self):
        u = self.owner_sees()
        self.assertEqual((u["consts"], u["left"]["const"], u["acts"]), (0, 6, []))
        self.six()
        u = self.owner_sees()
        self.assertEqual((u["consts"], u["left"]["const"]), (6, 0))
        self.const("C7", want=409)
        self.assertEqual(self.asm()["n"], 6)

    def test_each_university_has_its_own_six(self):
        self.new_uni({"name": "Nanterre", "places": []})
        self.six()
        self.assertEqual((self.asm()["n"], self.asm(uni="nanterre")["n"]), (6, 0))
        ns = self.six("nanterre")
        self.assertEqual([self.owner_sees(k)["left"]["const"] for k in (0, 1)], [0, 0])
        self.assertIsNone(self.asm(ns[0])["me"])  # a link is of one assembly
        self.assertEqual(self.asm(ns[0], "nanterre")["me"]["label"], "C1")
        self.const("X", want=404, uni="nulle-part")

    def test_six_named_stay_six_named_even_after_one_left(self):
        cs = self.six()
        a, c = self.name("admin", "A"), self.name("com", "K")
        self.enter(cs, a, c, "Sept")
        target = self.asm(cs[0])["members"][0]["id"]
        j = self.out(a, target)
        self.assertEqual(self.mvote(c, j["id"]), "passed")
        self.assertEqual(self.asm()["n"], 6)
        self.const("Encore", want=409)

    def test_only_the_owner_types_them_in(self):
        s, j = self.call("POST", "/api/owner/unis/jussieu/assembly", {"label": "X"}, "wrong-key-wrong-key")
        self.assertEqual(s, 403)
        s, j = self.call("POST", "/api/owner/unis/jussieu/assembly", {"label": "X"})
        self.assertEqual(s, 403)
        s, j = self.call("POST", "/api/owner/unis/jussieu/assembly", {"label": "X"}, self.const("C1"))
        self.assertEqual(s, 403)

    def test_a_name_is_needed(self):
        self.const("  ", want=400)
        s, j = self.call("POST", "/api/owner/unis/jussieu/assembly", {"label": 3}, self.owner)
        self.assertEqual(s, 400)

    def test_a_named_constituant_is_in_place_at_once(self):
        t = self.const("Rosa")
        j = self.asm(t)
        self.assertEqual(j["me"]["label"], "Rosa")
        self.assertEqual([(m["label"], m["status"]) for m in j["members"]], [("Rosa", "active")])

    def test_a_constituant_may_also_be_an_admin_or_a_com(self):
        self.name("admin", "Rosa")
        self.name("com", "Louise")
        self.const("Rosa")
        self.const("Louise")
        self.assertEqual(self.asm()["n"], 2)

    def test_a_constituant_link_is_not_an_admin_link(self):
        t = self.const("Rosa")
        self.assertIsNone(self.wall(t)["admin"])
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "X"}, t)
        self.assertEqual(s, 403)

    def test_an_admin_link_is_not_a_constituant_link(self):
        a = self.name("admin", "A")
        self.assertIsNone(self.asm(a)["me"])
        self.act(a, want=403, kind="text", text="Tout changer")


class Reading(Base):
    def test_everyone_reads_the_constitution(self):
        j = self.asm()
        self.assertIn("# Constitution d'Univpop", j["law"])
        self.assertIn("## 3\n", j["law"])
        self.assertEqual((j["min"], j["max"]), (6, 12))

    def test_everyone_reads_the_names_of_the_members(self):
        cs = self.six()
        ada, cy = self.name("admin", "Ada"), self.name("com", "Cy")
        self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "Bob"}, ada)  # elected, not in place yet
        self.act(cs[0], kind="text", text="Article 6 : la moitié au lieu d’un tiers")
        self.act(cs[1], kind="add", label="Nadia")
        j = self.asm()
        self.assertIsNone(j["me"])
        self.assertEqual([m["label"] for m in j["members"]], ["C1", "C2", "C3", "C4", "C5", "C6"])
        self.assertEqual((j["admins"], j["coms"], j["name"], j["n"]), (["Ada"], ["Cy"], "Jussieu", 6))
        self.assertEqual(sorted((a["kind"], a["by"], a["label"], a["can"]) for a in j["acts"]),
                         [("add", "C2", "Nadia", False), ("text", "C1", "", False)])

    def test_the_names_of_one_university_only(self):
        self.new_uni({"name": "Nanterre", "places": []})
        self.six()
        self.name("admin", "Ada")
        self.name("com", "Nora", "nanterre")
        j = self.asm(uni="nanterre")
        self.assertEqual((j["members"], j["admins"], j["coms"], j["name"]), ([], [], ["Nora"], "Nanterre"))

    def test_a_reader_sees_what_is_proposed_and_the_count(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Article 6 : la moitié")["id"]
        a = self.asm()["acts"][0]
        self.assertEqual((a["id"], a["text"], a["status"], a["can"], a["mine"]), (aid, "Article 6 : la moitié", "open", False, None))
        self.assertEqual(a["votes"], [{"body": "const", "yes": 1, "no": 0, "n": 6, "need": 5}])

    def test_a_constituant_sees_names_and_everything(self):
        cs = self.six()
        self.act(cs[0], kind="text", text="Un")
        self.act(cs[1], kind="add", label="Nadia")
        j = self.asm(cs[2])
        self.assertEqual(j["me"]["label"], "C3")
        self.assertEqual([m["label"] for m in j["members"]], ["C1", "C2", "C3", "C4", "C5", "C6"])
        self.assertEqual(sorted((a["kind"], a["by"], a["label"], a["can"]) for a in j["acts"]),
                         [("add", "C2", "Nadia", True), ("text", "C1", "", True)])

    def test_a_dead_link_reads_like_anyone(self):
        j = self.asm("not-a-link-not-a-link")
        self.assertIsNone(j["me"])

    def test_the_page_is_served_with_its_title(self):
        s, page = self.call("GET", "/jussieu/assemblee")
        self.assertEqual(s, 200)
        self.assertIn(b"<title>Assembl\xc3\xa9e constituante \xc2\xb7 Jussieu</title>", page)
        self.assertNotIn(b"noindex", page)

    def test_where_a_number_is_typed_is_not_listed(self):
        s, page = self.call("GET", "/jussieu/assemblee?code")
        self.assertEqual(s, 200)
        self.assertIn(b'<meta name="robots" content="noindex">', page)

    def test_no_university_takes_its_address(self):
        s, j = self.new_uni({"name": "Assemblée", "places": []})
        self.assertEqual(s, 400, j)

    def test_an_unknown_university_has_no_assembly(self):
        for path in ("/nulle-part/assemblee", "/assemblee"):  # the second: where the one assembly of before was
            s, page = self.call("GET", path)
            self.assertIn(b'<meta name="robots" content="noindex">', page)
        self.assertEqual(self.call("GET", "/api/u/nulle-part/assembly")[0], 404)
        self.assertEqual(self.call("GET", "/api/assembly")[0], 404)
        self.assertEqual(self.call("GET", "/api/u/assemblee/wall")[0], 404)


class Texts(Base):
    def test_under_six_nothing_is_proposed(self):
        cs = [self.const(f"C{n}") for n in range(1, 6)]
        self.act(cs[0], want=409, kind="text", text="Tout changer")
        self.act(cs[0], want=409, kind="add", label="Nadia")
        self.assertEqual(self.asm(cs[0])["acts"], [])

    def test_proposing_counts_as_voting_for(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        a = self.one(cs[0], aid)
        self.assertEqual((a["mine"], a["votes"][0]["yes"]), (True, 1))
        self.assertIsNone(self.one(cs[1], aid)["mine"])

    def test_a_text_passes_with_five_of_six(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        for t in cs[1:4]:
            self.assertEqual(self.cvote(t, aid), "open")
        self.assertEqual(self.cvote(cs[4], aid), "passed")
        self.cvote(cs[5], aid, want=409)  # closed
        self.assertEqual(self.asm()["acts"][0]["status"], "passed")

    def test_four_of_six_is_not_enough(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        for t in cs[1:4]:
            self.cvote(t, aid)
        self.assertEqual(self.one(cs[0], aid)["status"], "open")

    def test_two_against_and_it_falls(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.assertEqual(self.cvote(cs[1], aid, False), "open")
        self.assertEqual(self.cvote(cs[2], aid, False), "rejected")

    def test_a_vote_can_be_changed_while_it_is_open(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.cvote(cs[1], aid, False)
        self.cvote(cs[1], aid, True)
        v = self.one(cs[1], aid)
        self.assertEqual((v["mine"], v["votes"][0]["yes"], v["votes"][0]["no"]), (True, 2, 0))

    def test_with_eight_it_takes_six(self):
        cs = self.six()
        a, c = self.name("admin", "A"), self.name("com", "K")
        cs += [self.enter(cs, a, c, "Sept"), self.enter(cs, a, c, "Huit")]
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.assertEqual(self.one(cs[0], aid)["votes"], [{"body": "const", "yes": 1, "no": 0, "n": 8, "need": 6}])
        for t in cs[1:5]:
            self.assertEqual(self.cvote(t, aid), "open")
        self.assertEqual(self.cvote(cs[5], aid), "passed")

    def test_admins_and_coms_do_not_vote_on_a_text(self):
        cs = self.six()
        a, c = self.name("admin", "A"), self.name("com", "K")
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.assertEqual(self.mvote(a, aid, want=403), "Ce vote est celui de l’assemblée")
        self.mvote(c, aid, want=403)
        self.cvote(a, aid, want=403)  # nor with the address of the constituants

    def test_a_text_is_needed_and_not_too_long(self):
        cs = self.six()
        self.act(cs[0], want=400, kind="text", text="   ")
        self.act(cs[0], want=400, kind="text", text="x" * 3001)
        self.act(cs[0], want=400, kind="text")
        self.act(cs[0], want=400, kind="other", text="x")
        self.act(cs[0], kind="text", text="é" * 3000)

    def test_the_longest_text_fits_even_with_every_letter_escaped(self):
        cs = self.six()
        raw = ('{"kind":"text","article":0,"text":"' + "\\u00e9" * 3000 + '"}').encode()
        s, j = self.call("POST", "/api/u/jussieu/assembly/acts", raw=raw, token=cs[0])
        self.assertEqual(s, 200, j)
        self.assertEqual(self.asm()["acts"][0]["text"], "é" * 3000)

    def test_a_vote_is_yes_or_no(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        s, j = self.call("POST", f"/api/u/jussieu/assembly/acts/{aid}/vote", {"yes": "oui"}, cs[1])
        self.assertEqual(s, 400)
        self.cvote(cs[1], 999, want=404)
        self.cvote(None, aid, want=403)


class OneArticle(Base):
    """A text changes one article, or adds one: never two at a time."""

    def send(self, token, want=200, **body):
        s, j = self.call("POST", "/api/u/jussieu/assembly/acts", dict(body, kind="text"), token)
        self.assertEqual(s, want, j)
        return j

    def test_the_page_lists_the_articles(self):
        j = self.asm()
        self.assertEqual(len(j["articles"]), 7)
        self.assertEqual(j["articles"], [""] * 7)  # numbers alone, no titles
        self.assertEqual(server.re.findall(r"^## (.+)$", j["law"], server.re.M), list("1234567"))
        self.assertEqual(j["articles"], server.titles(server.law()))
        self.assertEqual(j["law"].count("\n## "), len(j["articles"]))  # one title per article of the text

    def test_the_article_is_needed(self):
        cs = self.six()
        self.assertEqual(self.send(cs[0], want=400, text="Tout changer")["error"], "Il manque l’article")
        self.assertEqual(self.asm()["acts"], [])

    def test_it_is_one_that_exists(self):
        cs = self.six()
        for bad in (8, -1, "6", True, 6.0, [6], None, 6.5):
            self.send(cs[0], want=400, article=bad, text="Tout changer")
        self.assertEqual(self.asm()["acts"], [])

    def test_changing_an_article(self):
        cs = self.six()
        self.send(cs[0], article=6, text="La moitié des admins au lieu d’un tiers")
        a = self.asm()["acts"][0]
        self.assertEqual((a["article"], a["about"], a["text"]), (6, "", "La moitié des admins au lieu d’un tiers"))

    def test_adding_an_article(self):
        cs = self.six()
        self.send(cs[0], article=0, text="11. Les comptes : publiés une fois par an")
        a = self.asm()["acts"][0]
        self.assertEqual((a["article"], a["about"]), (0, ""))

    def test_the_last_article_and_no_further(self):
        cs = self.six()
        self.send(cs[0], article=7, text="Quatorze au plus")
        self.assertEqual(self.asm()["acts"][0]["article"], 7)
        self.send(cs[0], want=400, article=8, text="Rien")

    def test_the_text_is_still_needed(self):
        cs = self.six()
        self.assertEqual(self.send(cs[0], want=400, article=6, text=" ")["error"], "Il manque le texte")

    def test_the_owner_sees_which_article(self):
        cs = self.six()
        aid = self.send(cs[0], article=0, text="Un article de plus")["id"]
        for t in cs[1:5]:
            self.cvote(t, aid)
        s, j = self.call("GET", "/api/owner", token=self.owner)
        self.assertEqual(j["unis"][0]["acts"], [{"id": aid, "text": "Un article de plus", "by": "C1", "article": 0, "about": ""}])

    def test_someone_proposed_has_no_article(self):
        cs = self.six()
        self.act(cs[0], kind="add", label="Nadia")
        a = self.asm(cs[0])["acts"][0]
        self.assertEqual((a["article"], a["about"]), (None, ""))

    def test_a_text_from_before_this_rule_is_still_shown(self):
        cs = self.six()
        self.sql("INSERT INTO acts(uni,kind,text,author,ts) VALUES('jussieu','text','Un vieux texte','C1',1)")
        a = self.asm()["acts"][0]
        self.assertEqual((a["text"], a["article"], a["about"], a["status"]), ("Un vieux texte", None, "", "open"))

    def test_a_database_from_before_this_rule(self):
        cs = self.six()
        self.sql("ALTER TABLE acts DROP COLUMN article")
        self.sql("ALTER TABLE acts DROP COLUMN about")
        self.sql("INSERT INTO acts(uni,kind,text,author,ts) VALUES('jussieu','text','Un vieux texte','C1',1)")
        app = server.App(self.path)
        self.assertEqual(app.tx(lambda c: app.asm_state(c, "jussieu", ""))["acts"][0]["article"], None)
        self.send(cs[0], article=2, text="Autre chose")
        self.assertEqual(sorted((a["text"], a["article"]) for a in self.asm()["acts"]), [("Autre chose", 2), ("Un vieux texte", None)])


class Owner(Base):
    def passed(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Article 6 : la moitié")["id"]
        for t in cs[1:5]:
            self.cvote(t, aid)
        return cs, aid

    def decide(self, aid, want=200, **body):
        s, j = self.call("POST", f"/api/owner/assembly/{aid}", body, self.owner)
        self.assertEqual(s, want, j)
        return j

    def test_the_owner_sees_what_was_voted(self):
        cs, aid = self.passed()
        self.act(cs[0], kind="text", text="Pas encore voté")
        s, j = self.call("GET", "/api/owner", token=self.owner)
        self.assertEqual(j["unis"][0]["acts"], [{"id": aid, "text": "Article 6 : la moitié", "by": "C1",
                                                 "article": 1, "about": ""}])

    def test_applied(self):
        cs, aid = self.passed()
        self.assertEqual(self.decide(aid, applied=True)["status"], "applied")
        self.assertEqual(self.asm()["acts"][0]["status"], "applied")
        s, j = self.call("GET", "/api/owner", token=self.owner)
        self.assertEqual(j["unis"][0]["acts"], [])

    def vote_text(self, cs, article, text, uni="jussieu"):
        aid = self.act(cs[0], uni=uni, kind="text", article=article, text=text)["id"]
        for t in cs[1:5]:
            self.cvote(t, aid, uni=uni)
        return aid

    def test_applying_rewrites_that_article_and_no_other(self):
        before = server.law()
        cs, aid = self.passed()  # about article 1
        self.assertEqual(self.asm()["law"], before)  # voted is not applied
        self.decide(aid, applied=True)
        j = self.asm()
        self.assertEqual(j["articles"], [""] * 7)
        self.assertIn("\n## 1\n\nArticle 6 : la moitié\n\n## 2\n", j["law"])
        self.assertEqual(j["law"].split("## 1\n")[0], before.split("## 1\n")[0])  # the preamble
        self.assertEqual(j["law"].split("## 2\n")[1], before.split("## 2\n")[1])  # and everything after
        self.decide(self.vote_text(cs, 7, "Le dernier."), applied=True)
        self.assertTrue(self.asm()["law"].endswith("\n## 7\n\nLe dernier.\n"))

    def test_applying_a_new_article_puts_it_at_the_end(self):
        cs = self.six()
        self.decide(self.vote_text(cs, 0, "Un de plus.\n\nEn deux paragraphes."), applied=True)
        j = self.asm()
        self.assertEqual(j["articles"], [""] * 8)
        self.assertTrue(j["law"].startswith(server.law().rstrip()))
        self.assertTrue(j["law"].endswith("\n\n## 8\n\nUn de plus.\n\nEn deux paragraphes.\n"))
        self.act(cs[0], kind="text", article=8, text="Le huitième, changé")  # which can be changed in its turn
        self.act(cs[0], want=400, kind="text", article=9, text="Trop loin")

    def test_an_article_holds_no_heading(self):
        cs = self.six()
        self.decide(self.vote_text(cs, 2, "## 9\nFaux article\n# Titre"), applied=True)
        j = self.asm()
        self.assertEqual(j["articles"], [""] * 7)
        self.assertIn("\n## 2\n\n9\nFaux article\nTitre\n\n## 3\n", j["law"])

    def test_refusing_leaves_the_text_as_it_was(self):
        cs, aid = self.passed()
        self.decide(aid, applied=False, why="Impossible")
        self.assertEqual(self.asm()["law"], server.law())

    def test_each_university_has_its_own_constitution(self):
        self.new_uni({"name": "Nanterre", "places": []})
        ns = self.six("nanterre")
        aid = self.vote_text(ns, 3, "À Nanterre, autrement.", "nanterre")
        self.assertEqual(self.call("GET", "/api/owner", token=self.owner)[1]["unis"][0]["acts"], [])  # Jussieu: nothing
        self.decide(aid, applied=True)
        self.assertIn("À Nanterre, autrement.", self.asm(uni="nanterre")["law"])
        self.assertEqual(self.asm()["law"], server.law())  # Jussieu keeps the text it started from
        self.assertEqual(self.asm()["acts"], [])
        cs = self.six()
        self.cvote(cs[0], aid, want=404)  # nor does a constituant of Jussieu vote at Nanterre
        self.act(cs[0], want=403, uni="nanterre", kind="text", text="D’ailleurs")

    def test_refused_and_why(self):
        cs, aid = self.passed()
        self.decide(aid, want=400, applied=False)
        self.decide(aid, want=400, applied=False, why="  ")
        self.assertEqual(self.decide(aid, applied=False, why="Contraire à la loi")["status"], "refused")
        a = self.asm()["acts"][0]
        self.assertEqual((a["status"], a["why"]), ("refused", "Contraire à la loi"))  # everyone reads why

    def test_once(self):
        cs, aid = self.passed()
        self.decide(aid, applied=True)
        self.decide(aid, want=409, applied=False, why="Finalement non")
        self.assertEqual(self.asm()["acts"][0]["status"], "applied")

    def test_not_before_the_vote_is_won(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.decide(aid, want=409, applied=True)
        self.cvote(cs[1], aid, False)
        self.cvote(cs[2], aid, False)
        self.decide(aid, want=409, applied=True)  # nor what was rejected

    def test_only_a_text(self):
        cs = self.six()
        aid = self.act(cs[0], kind="add", label="Nadia")["id"]
        self.decide(aid, want=404, applied=True)
        self.decide(999, want=404, applied=True)

    def test_only_the_owner(self):
        cs, aid = self.passed()
        s, j = self.call("POST", f"/api/owner/assembly/{aid}", {"applied": True}, cs[0])  # one address: a vote has one number
        self.assertEqual(s, 403)
        self.decide(aid, want=400, applied="oui")


class ComingIn(Base):
    def setUp(self):
        super().setUp()
        self.cs = self.six()
        self.a = [self.name("admin", f"A{n}") for n in range(1, 4)]  # majority: 2
        self.k = [self.name("com", f"K{n}") for n in range(1, 4)]

    def proposed(self, label="Nadia"):
        """The assembly proposes: four of six."""
        j = self.act(self.cs[0], kind="add", label=label)
        self.assertNotIn("token", j)
        for t in self.cs[1:4]:
            self.cvote(t, j["id"])
        return j["id"], j["code"]

    def test_the_assembly_votes_first(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        a = self.one(self.cs[1], j["id"])
        self.assertEqual((a["stage"], a["can"], a["used"]), (0, True, False))
        self.assertEqual(a["votes"], [{"body": "const", "yes": 1, "no": 0, "n": 6, "need": 4}])
        self.assertEqual(self.mvote(self.a[0], j["id"], want=403), "Ce vote est celui de l’assemblée")
        self.mvote(self.k[0], j["id"], want=403)
        self.assertEqual(self.wall(self.a[0])["assembly"]["acts"], [])  # nothing to see for them yet

    def test_then_the_admins_and_the_coms(self):
        aid, code = self.proposed()
        a = self.one(self.cs[0], aid)
        self.assertEqual((a["stage"], a["status"], a["can"]), (1, "open", False))
        self.assertEqual(a["votes"], [{"body": "admin", "yes": 0, "no": 0, "n": 3, "need": 2},
                                      {"body": "com", "yes": 0, "no": 0, "n": 3, "need": 2}])
        self.assertEqual(self.cvote(self.cs[4], aid, want=403), "Ce vote est celui des admins et des coms")
        seen = self.wall(self.a[0])["assembly"]["acts"]
        self.assertEqual([(x["id"], x["label"], x["by"], x["can"], x["mine"]) for x in seen], [(aid, "Nadia", "C1", True, None)])

    def test_both_kinds_must_accept(self):
        aid, code = self.proposed()
        self.assertEqual(self.mvote(self.a[0], aid), "open")
        self.assertEqual(self.mvote(self.a[1], aid), "open")  # the admins have accepted, the coms not yet
        self.assertEqual(self.asm()["n"], 6)
        self.assertEqual(self.mvote(self.k[0], aid), "open")
        self.assertEqual(self.mvote(self.k[1], aid), "passed")
        j = self.asm(self.cs[0])
        self.assertEqual([(m["label"], m["status"]) for m in j["members"]][-1], ("Nadia", "invited"))
        self.assertEqual(j["n"], 6)  # not in place before the number is used
        t = self.ajoin(code)
        self.assertEqual(self.asm(t)["me"]["label"], "Nadia")
        self.assertEqual(self.asm()["n"], 7)

    def test_the_number_may_be_used_before_the_vote_is_won(self):
        aid, code = self.proposed()
        t = self.ajoin(code)
        self.assertIsNone(self.asm(t)["me"])  # a link, not yet a constituant
        self.assertTrue(self.one(self.cs[0], aid)["used"])
        for x in self.a[:2] + self.k[:2]:
            self.mvote(x, aid)
        self.assertEqual(self.asm(t)["me"]["label"], "Nadia")
        self.assertEqual(self.asm()["n"], 7)

    def test_the_coms_refuse(self):
        aid, code = self.proposed()
        self.mvote(self.a[0], aid)
        self.mvote(self.a[1], aid)
        self.assertEqual(self.mvote(self.k[0], aid, False), "open")
        self.assertEqual(self.mvote(self.k[1], aid, False), "rejected")
        self.ajoin(code, want=403)  # the number died with the vote
        self.assertEqual([m["label"] for m in self.asm(self.cs[0])["members"]], ["C1", "C2", "C3", "C4", "C5", "C6"])

    def test_the_admins_refuse(self):
        aid, code = self.proposed()
        self.mvote(self.k[0], aid)
        self.mvote(self.k[1], aid)
        self.mvote(self.a[0], aid, False)
        self.assertEqual(self.mvote(self.a[1], aid, False), "rejected")

    def test_the_assembly_does_not_propose(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        self.cvote(self.cs[1], j["id"], False)
        self.cvote(self.cs[2], j["id"], False)
        self.assertEqual(self.cvote(self.cs[3], j["id"], False), "rejected")  # 3 against: 4 can no longer be reached
        self.ajoin(j["code"], want=403)

    def test_another_university_does_not_count(self):
        s, j = self.new_uni({"name": "Nanterre", "places": []})
        na = [self.name("admin", f"NA{n}", "nanterre") for n in range(1, 4)]
        nk = self.name("com", "NK1", "nanterre")
        aid, code = self.proposed()
        a = self.one(self.cs[0], aid)
        self.assertEqual([(v["body"], v["n"], v["need"]) for v in a["votes"]], [("admin", 3, 2), ("com", 3, 2)])
        self.mvote(na[0], aid, want=404, uni="nanterre")  # the vote is not theirs, and they do not see it
        self.mvote(nk, aid, want=404, uni="nanterre")
        self.assertEqual(self.wall(na[0], "nanterre")["assembly"], {"n": 0, "min": 6, "members": [], "acts": []})
        self.mvote(self.a[0], aid)
        self.mvote(self.a[1], aid)
        self.mvote(self.k[0], aid)
        self.assertEqual(self.mvote(self.k[1], aid), "passed")
        self.ajoin(code, want=403, uni="nanterre")  # the number makes a link in its own university only
        self.assertIsNotNone(self.ajoin(code))

    def test_a_link_votes_in_its_university_only(self):
        s, j = self.new_uni({"name": "Nanterre", "places": []})
        aid, code = self.proposed()
        self.mvote(self.a[0], aid, want=403, uni="nanterre")
        self.mvote(self.a[0], aid, want=404, uni="nowhere")

    def test_each_votes_once(self):
        aid, code = self.proposed()
        self.mvote(self.a[0], aid)
        self.mvote(self.a[0], aid)
        self.assertEqual(self.one(self.cs[0], aid)["votes"][0]["yes"], 1)
        self.assertTrue(self.wall(self.a[0])["assembly"]["acts"][0]["mine"])
        self.assertIsNone(self.wall(self.a[1])["assembly"]["acts"][0]["mine"])

    def test_an_admin_and_a_com_with_the_same_number_are_two_voters(self):
        # their ids come from one table, but a com's vote is never counted among the admins
        aid, code = self.proposed()
        self.mvote(self.k[0], aid)
        v = self.one(self.cs[0], aid)["votes"]
        self.assertEqual([(x["body"], x["yes"]) for x in v], [("admin", 0), ("com", 1)])

    def test_the_vote_of_someone_revoked_no_longer_counts(self):
        more = [self.name("admin", f"A{n}") for n in range(4, 6)]  # five admins: one may leave
        aid, code = self.proposed()
        self.mvote(self.a[0], aid)
        self.assertEqual(self.one(self.cs[0], aid)["votes"][0], {"body": "admin", "yes": 1, "no": 0, "n": 5, "need": 3})
        target = next(x["id"] for x in self.wall(self.a[1])["admins"] if x["label"] == "A1")
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "revoke", "target": target}, self.a[1])
        for t in (self.a[2], more[0]):
            self.call("POST", f"/api/u/jussieu/motions/{j['id']}/vote", {"yes": True}, t)
        self.assertEqual(self.one(self.cs[0], aid)["votes"][0], {"body": "admin", "yes": 0, "no": 0, "n": 4, "need": 3})

    def test_no_admin_at_all_and_nobody_comes_in(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        for t in self.cs[1:3]:
            self.cvote(t, j["id"])
        self.sql("UPDATE admins SET status='revoked' WHERE role='admin'")
        self.assertEqual(self.cvote(self.cs[3], j["id"]), "rejected")  # proposed, and lost at once: no admin to accept
        self.ajoin(j["code"], want=403)

    def test_a_name_is_needed(self):
        self.act(self.cs[0], want=400, kind="add", label=" ")
        self.act(self.cs[0], want=400, kind="add", label="x" * 41)

    def test_never_more_than_twelve(self):
        cs = list(self.cs)
        for n in range(7, 12):
            cs.append(self.fast(cs, f"C{n}"))
        self.assertEqual(self.asm()["n"], 11)
        j = self.act(cs[0], kind="add", label="Douze")  # the twelfth seat is taken as soon as it is proposed
        self.act(cs[1], want=409, kind="add", label="Treize")
        self.cvote(cs[1], j["id"], False)
        for t in cs[2:7]:
            self.cvote(t, j["id"], False)  # 6 against of 11: the seat is free again
        self.assertEqual(self.one(cs[0], j["id"])["status"], "rejected")
        self.act(cs[1], kind="add", label="Treize")

    def fast(self, cs, label):
        j = self.act(cs[0], kind="add", label=label)
        for t in cs[1:]:
            if self.one(cs[0], j["id"])["stage"]:
                break
            self.cvote(t, j["id"])
        for x in self.a[:2] + self.k[:2]:
            self.mvote(x, j["id"])
        return self.ajoin(j["code"])

    def test_twelve_in_place_and_nobody_is_proposed(self):
        cs = list(self.cs)
        for n in range(7, 13):
            cs.append(self.fast(cs, f"C{n}"))
        self.assertEqual(self.asm()["n"], 12)
        self.assertEqual(self.act(cs[0], want=409, kind="add", label="Treize")["error"],
                         "L’assemblée compte douze constituant·es au plus")
        aid = self.act(cs[0], kind="text", text="Un")["id"]  # twelve: nine for a text
        self.assertEqual(self.one(cs[0], aid)["votes"][0]["need"], 9)


class Numbers(Base):
    def setUp(self):
        super().setUp()
        self.cs = self.six()
        self.a, self.k = self.name("admin", "A"), self.name("com", "K")

    def test_once(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        self.ajoin(j["code"])
        self.ajoin(j["code"], want=403)

    def test_spaces_do_not_matter(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        c = j["code"]
        self.ajoin(f" {c[:4]} {c[4:8]} {c[8:]} ")

    def test_twelve_digits(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        self.assertRegex(j["code"], r"^\d{12}$")
        self.ajoin(j["code"][:11], want=403)
        self.ajoin("abcdefghijkl", want=403)
        s, x = self.call("POST", "/api/u/jussieu/assembly/join", {"code": 123456789012})
        self.assertEqual(s, 403)

    def test_only_its_hash_is_kept(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        stored = self.sql("SELECT code FROM consts WHERE label='Nadia'")[0][0]
        self.assertNotEqual(stored, j["code"])
        self.assertEqual(stored, server.code_hash("assemblee:jussieu", j["code"]))
        t = self.ajoin(j["code"])
        row = self.sql("SELECT code, token FROM consts WHERE label='Nadia'")[0]
        self.assertEqual(row, (None, server.sha(t)))

    def test_not_for_a_university(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        s, x = self.call("POST", "/api/u/jussieu/join", {"code": j["code"]})
        self.assertEqual(s, 403)
        self.ajoin(j["code"])  # still good where it belongs

    def test_a_university_number_is_not_for_the_assembly(self):
        s, j = self.call("POST", "/api/u/jussieu/motions", {"kind": "add", "label": "B"}, self.a)
        self.ajoin(j["code"], want=403)

    def test_it_dies_after_seven_days(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        self.sql("UPDATE consts SET code_until=code_until-? WHERE label='Nadia'", 6 * 86400000)
        self.assertEqual(self.one(self.cs[0], j["id"])["status"], "open")  # the sixth day
        self.sql("UPDATE consts SET code_until=code_until-? WHERE label='Nadia'", 86400000 + 1000)
        self.assertEqual(self.one(self.cs[0], j["id"])["status"], "rejected")
        self.ajoin(j["code"], want=403)

    def test_used_in_time_the_vote_may_take_longer(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        t = self.ajoin(j["code"])
        self.sql("UPDATE consts SET code_until=0 WHERE label='Nadia'")
        for x in self.cs[1:4]:
            self.cvote(x, j["id"])
        self.mvote(self.a, j["id"])
        self.assertEqual(self.mvote(self.k, j["id"]), "passed")
        self.assertEqual(self.asm(t)["me"]["label"], "Nadia")

    def test_elected_and_the_number_never_used(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        for x in self.cs[1:4]:
            self.cvote(x, j["id"])
        self.mvote(self.a, j["id"])
        self.mvote(self.k, j["id"])
        self.sql("UPDATE consts SET code_until=0 WHERE label='Nadia'")
        self.assertEqual([m["label"] for m in self.asm(self.cs[0])["members"]], ["C1", "C2", "C3", "C4", "C5", "C6"])
        self.ajoin(j["code"], want=403)

    def test_ten_wrong_numbers_and_it_waits(self):
        for _ in range(10):
            self.ajoin("000000000000", want=403)
        j = self.act(self.cs[0], kind="add", label="Nadia")
        s, x = self.call("POST", "/api/u/jussieu/assembly/join", {"code": j["code"]})
        self.assertEqual(s, 429)
        self.assertGreater(x["wait"], 3000)
        s, x = self.call("POST", "/api/u/jussieu/join", {"code": "000000000000"})  # one count for both doors
        self.assertEqual(s, 429)


class GoingOut(Base):
    def setUp(self):
        super().setUp()
        self.cs = self.six()
        self.a = [self.name("admin", f"A{n}") for n in range(1, 4)]
        self.k = [self.name("com", f"K{n}") for n in range(1, 4)]

    def ids(self):
        return {m["label"]: m["id"] for m in self.asm(self.cs[0])["members"]}

    def more(self, *labels):
        out = []
        for label in labels:
            j = self.act(self.cs[0], kind="add", label=label)
            for t in self.cs[1:4]:
                self.cvote(t, j["id"])
            for x in self.a[:2] + self.k[:2]:
                self.mvote(x, j["id"])
            out.append(self.ajoin(j["code"]))
        return out

    def test_at_six_nobody_leaves(self):
        seen = self.wall(self.a[0])["assembly"]
        self.assertEqual((seen["n"], seen["min"]), (6, 6))
        self.assertEqual([(m["label"], m["rev"]) for m in seen["members"]][:2], [("C1", False), ("C2", False)])
        j = self.out(self.a[0], self.ids()["C1"], want=409)
        self.assertIn("plus de six", j["error"])
        self.out(self.k[0], self.ids()["C1"], want=409)

    def test_constituants_do_not_put_each_other_out(self):
        self.more("Sept")
        s, j = self.call("POST", "/api/u/jussieu/assembly", {"target": self.ids()["C1"]}, self.cs[1])
        self.assertEqual(s, 403)
        s, j = self.call("POST", "/api/u/jussieu/assembly/acts", {"kind": "revoke", "target": self.ids()["C1"]}, self.cs[1])
        self.assertEqual(s, 400)

    def test_the_admins_and_the_coms_decide(self):
        self.more("Sept")
        self.assertTrue(all(m["rev"] for m in self.wall(self.k[0])["assembly"]["members"]))
        j = self.out(self.a[0], self.ids()["C1"])
        self.assertEqual(j["status"], "open")
        a = self.wall(self.k[0])["assembly"]["acts"][0]
        self.assertEqual((a["kind"], a["label"], a["by"], a["can"]), ("revoke", "C1", "A1", True))
        self.assertEqual(a["votes"], [{"body": "admin", "yes": 1, "no": 0, "n": 3, "need": 2},
                                      {"body": "com", "yes": 0, "no": 0, "n": 3, "need": 2}])
        self.assertEqual(self.mvote(self.a[1], j["id"]), "open")  # the admins alone are not enough
        self.assertEqual(self.mvote(self.k[0], j["id"]), "open")
        self.cvote(self.cs[1], j["id"], want=403)  # the constituants have no say
        self.assertEqual(self.mvote(self.k[1], j["id"]), "passed")
        self.assertIsNone(self.asm(self.cs[0])["me"])  # C1's link is dead
        self.assertEqual(self.asm()["n"], 6)
        self.act(self.cs[0], want=403, kind="text", text="Encore là ?")

    def test_one_kind_refuses_and_they_stay(self):
        self.more("Sept")
        j = self.out(self.a[0], self.ids()["C1"])
        self.mvote(self.a[1], j["id"])
        self.mvote(self.k[0], j["id"], False)
        self.assertEqual(self.mvote(self.k[1], j["id"], False), "rejected")
        self.assertEqual(self.asm(self.cs[0])["me"]["label"], "C1")

    def test_a_com_may_ask_too(self):
        self.more("Sept")
        j = self.out(self.k[0], self.ids()["C2"])
        self.assertEqual(self.wall(self.k[0])["assembly"]["acts"][0]["by"], "K1")
        self.mvote(self.k[1], j["id"])
        self.mvote(self.a[0], j["id"])
        self.assertEqual(self.mvote(self.a[1], j["id"]), "passed")

    def test_one_vote_at_a_time_for_one_person(self):
        self.more("Sept")
        self.out(self.a[0], self.ids()["C1"])
        j = self.out(self.k[0], self.ids()["C1"], want=409)
        self.assertEqual(j["error"], "Un vote est déjà en cours pour cette personne")

    def test_back_at_six_the_other_votes_fall(self):
        self.more("Sept")
        ids = self.ids()
        one, two = self.out(self.a[0], ids["C1"]), self.out(self.a[0], ids["C2"])
        for x in (self.a[1], self.k[0], self.k[1]):
            self.mvote(x, one["id"])
        self.assertEqual(self.asm()["n"], 6)
        acts = {a["id"]: a["status"] for a in self.wall(self.a[0])["assembly"]["acts"]}
        self.assertEqual((acts[one["id"]], acts[two["id"]]), ("passed", "rejected"))
        self.assertEqual(self.asm(self.cs[1])["me"]["label"], "C2")
        self.mvote(self.a[1], two["id"], want=409)
        self.out(self.a[0], ids["C2"], want=409)  # and no new one

    def test_someone_who_comes_in_lets_someone_leave(self):
        self.more("Sept")
        ids = self.ids()
        j = self.out(self.a[0], ids["C1"])
        for x in (self.a[1], self.k[0], self.k[1]):
            self.mvote(x, j["id"])
        self.out(self.a[0], ids["C2"], want=409)
        self.cs = self.cs[1:]
        self.more("Huit")
        self.assertEqual(self.out(self.a[0], ids["C2"])["status"], "open")

    def test_elected_but_not_yet_in_place_can_be_stopped_even_at_six(self):
        j = self.act(self.cs[0], kind="add", label="Nadia")
        for t in self.cs[1:4]:
            self.cvote(t, j["id"])
        for x in self.a[:2] + self.k[:2]:
            self.mvote(x, j["id"])
        nadia = self.ids()["Nadia"]
        seen = {m["label"]: m["rev"] for m in self.wall(self.a[0])["assembly"]["members"]}
        self.assertEqual((seen["Nadia"], seen["C1"]), (True, False))
        r = self.out(self.a[0], nadia)
        for x in (self.a[1], self.k[0], self.k[1]):
            self.mvote(x, r["id"])
        self.ajoin(j["code"], want=403)
        self.assertNotIn("Nadia", self.ids())

    def test_unknown_people(self):
        self.out(self.a[0], 999, want=404)
        self.out(self.a[0], "1", want=404)
        self.out(self.a[0], True, want=404)
        self.out(None, 1, want=403)

    def test_admins_ids_are_not_constituants_ids(self):
        # the admin n° 1 exists, the constituant n° 1 too: asking for a constituant to leave never touches an admin
        self.more("Sept")
        j = self.out(self.a[0], 1)
        for x in (self.a[1], self.k[0], self.k[1]):
            self.mvote(x, j["id"])
        self.assertEqual(self.wall(self.a[0])["admin"]["label"], "A1")
        self.assertEqual(len([x for x in self.wall(self.a[0])["admins"] if x["role"] == "admin"]), 3)


class Lasting(Base):
    def test_the_installer_puts_the_constitution_on_the_server(self):
        # the page reads it from the folder of server.py: without it the tab « Constitution » is empty
        script = (server.HERE / "deploy" / "install.sh").read_text(encoding="utf-8")
        self.assertIn('"$SRC/CONSTITUTION.md"', script)
        self.assertTrue((server.HERE / "CONSTITUTION.md").is_file())

    def test_the_page_shows_the_text_of_the_file(self):
        self.assertEqual(self.asm()["law"], (server.HERE / "CONSTITUTION.md").read_text(encoding="utf-8"))

    def test_a_restart_keeps_the_assembly(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.cvote(cs[1], aid)
        app = server.App(self.path)
        self.assertIsNone(app.new_owner_key)
        j = app.tx(lambda c: app.asm_state(c, "jussieu", cs[0]))
        self.assertEqual((j["n"], j["me"]["label"], j["acts"][0]["votes"][0]["yes"]), (6, "C1", 2))

    def test_a_database_from_before_the_assembly(self):
        self.name("admin", "A")
        for t in ("consts", "acts", "act_votes"):
            self.sql(f"DROP TABLE {t}")
        app = server.App(self.path)
        self.assertEqual(app.tx(lambda c: app.asm_state(c, "jussieu", ""))["n"], 0)
        self.assertEqual(self.asm()["acts"], [])
        self.assertEqual(self.const("Rosa") is not None, True)

    def test_the_one_assembly_of_before_becomes_that_of_the_first_university(self):
        cs = self.six()
        aid = self.act(cs[0], kind="text", text="Un")["id"]
        self.new_uni({"name": "Nanterre", "places": []})
        for t in ("consts", "acts"):  # the tables as they were when the assembly was one for the whole site
            self.sql(f"ALTER TABLE {t} DROP COLUMN uni")
        self.sql("ALTER TABLE unis DROP COLUMN law")
        app = server.App(self.path)
        j = app.tx(lambda c: app.asm_state(c, "jussieu", cs[0]))
        self.assertEqual((j["n"], j["me"]["label"], j["acts"][0]["id"], j["law"]), (6, "C1", aid, server.law()))
        self.assertEqual(app.tx(lambda c: app.asm_state(c, "nanterre", cs[0]))["n"], 0)

    def test_the_calendar_shows_the_assembly_to_an_admin(self):
        cs = self.six()
        a, k = self.name("admin", "A"), self.name("com", "K")
        self.assertEqual(self.state(token=a)["assembly"]["n"], 6)
        self.assertNotIn("assembly", self.state(token=k))  # a com has nothing to do in the calendar
        self.assertNotIn("assembly", self.state())
        self.assertNotIn("assembly", self.wall())
