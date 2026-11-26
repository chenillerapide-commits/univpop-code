"""Tests for import_linktree.py: a small Linktree page is built here and copied to a real test server."""
import json
import os

import import_linktree as lt
from test_wall import PDF, Base


def linktree(links):
    """A page the way Linktree writes it: everything is in one block of JSON."""
    data = {"props": {"pageProps": {"links": links}}}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></body></html>'.encode()


LINKS = [
    {"id": "1", "type": "CLASSIC", "title": "Université populaire", "url": "https://univpop.fr/jussieu", "parent": None},
    {"id": "2", "type": "INSTAGRAM_PROFILE", "title": "Instagram", "url": "https://www.instagram.com/exemple", "parent": None},
    {"id": "3", "type": "CLASSIC", "title": "Une pétition - Une pétition - " + "Le site des pétitions " * 6,
     "url": "https://example.org/petition", "parent": None},
    {"id": "10", "type": "GROUP", "title": "Comptes-rendus des AGs étudiantes", "url": "", "parent": None},
    {"id": "11", "type": "GROUP", "title": "Tracts", "url": None, "parent": None},
    {"id": "20", "type": "EXTENSION", "title": "AG du 02/11/2026 (2nde partie à 16h)",
     "url": "https://files.example.org/a.pdf", "parent": {"id": 10, "context": {}}},
    {"id": "21", "type": "EXTENSION", "title": "AG du 01/10/2026", "url": "https://files.example.org/b.PDF", "parent": "10"},
    {"id": "22", "type": "EXTENSION", "title": "Pourquoi nous occupons", "url": "https://files.example.org/c.pdf", "parent": 11},
    {"id": "23", "type": "HEADER", "title": "Un titre sans adresse", "url": "", "parent": None},
]


class Reading(__import__("unittest").TestCase):
    def test_the_links_with_their_group(self):
        got = lt.read(linktree(LINKS).decode())
        self.assertEqual(len(got), 6)                         # the groups and the title without an address are not links
        self.assertEqual(got[0], ("Université populaire", "https://univpop.fr/jussieu", ""))
        self.assertEqual([g for _, _, g in got[3:]], ["Comptes-rendus des AGs étudiantes"] * 2 + ["Tracts"])

    def test_a_page_that_is_not_a_linktree(self):
        for page in ("<html></html>", '<script id="__NEXT_DATA__">{"props":{}}</script>', '<script id="__NEXT_DATA__">oops</script>'):
            with self.assertRaises(SystemExit):
                lt.read(page)

    def test_what_each_link_becomes(self):
        got = lt.items(lt.read(linktree(LINKS).decode()), "univpop.fr", "2026-11-14")
        self.assertEqual([(k, d["title"], d["date"], d["group"], d["level"]) for k, d, _ in got], [
            ("lien", "Instagram", "", "", 4),                 # the link to the site itself is left out
            ("lien", "Une pétition", "", "", 4),
            ("cr", "AG du 2 novembre (2nde partie à 16h)", "2026-11-02", "AGs étudiantes", 2),
            ("cr", "AG du 1er octobre", "2026-10-01", "AGs étudiantes", 2),
            ("article", "Pourquoi nous occupons", "2026-11-14", "Tracts", 2)])
        self.assertEqual([(d["net"], d["url"], pdf) for _, d, pdf in got][:3], [
            ("insta", "https://www.instagram.com/exemple", None), ("", "https://example.org/petition", None),
            ("", "", "https://files.example.org/a.pdf")])

    def test_names(self):
        self.assertEqual(lt.group_name("Comptes-rendus des AGs du personnel"), "AGs du personnel")
        self.assertEqual(lt.group_name("CR de l’intersyndicale"), "Intersyndicale")
        self.assertEqual(lt.group_name("Comptes rendus"), "Comptes rendus")
        self.assertEqual(lt.group_name("x" * 60)[-1], "…")
        self.assertEqual(lt.dated("AG du 31/02/2026", "2026-11-14"), ("AG du 31/02/2026", "2026-11-14"))   # not a day
        self.assertEqual(lt.dated("Sans date", "2026-11-14"), ("Sans date", "2026-11-14"))


class Copying(Base):
    def setUp(self):
        super().setUp()
        self.link = f"http://127.0.0.1:{self.port}/jussieu#com={self.first_admin()}"
        own = dict(LINKS[0], url=f"http://127.0.0.1:{self.port}/jussieu")   # the Linktree's link to this very site
        self.pages = {"https://linktr.ee/exemple": linktree([own] + LINKS[1:]), "https://files.example.org/a.pdf": PDF + b"a",
                      "https://files.example.org/b.PDF": PDF + b"b", "https://files.example.org/c.pdf": PDF + b"c"}
        self.said = []

    def fetch(self, url):
        if url not in self.pages:
            raise OSError("introuvable")
        return self.pages[url]

    def run_it(self, name="exemple", link=None):
        return lt.run(name, link or self.link, fetch=self.fetch, today="2026-11-14", log=self.said.append)

    def test_everything_is_copied_once(self):
        self.assertEqual(self.run_it(), (5, 0, 0))
        items = self.state()["items"]
        self.assertEqual([(i["kind"], i["title"], i["group"]) for i in items][2:], [
            ("cr", "AG du 2 novembre (2nde partie à 16h)", "AGs étudiantes"), ("cr", "AG du 1er octobre", "AGs étudiantes"),
            ("article", "Pourquoi nous occupons", "Tracts")])
        self.assertEqual(self.call("GET", "/jussieu/3.pdf"), (200, PDF + b"a"))   # the site has the file itself
        self.assertEqual(self.call("GET", "/jussieu/5.pdf"), (200, PDF + b"c"))
        self.assertEqual([i["url"] for i in items][2:], ["", "", ""])
        self.assertEqual(len(os.listdir(self.app.files)), 3)
        self.assertEqual(self.run_it("https://linktr.ee/exemple"), (0, 5, 0))     # again: nothing twice
        self.assertEqual(len(self.state()["items"]), 5)
        self.assertEqual(self.said[-1], "0 ajoutés, 5 déjà là, 0 à revoir")

    def test_a_pdf_that_cannot_be_copied_stays_a_link(self):
        del self.pages["https://files.example.org/b.PDF"]
        self.pages["https://files.example.org/c.pdf"] = b"<html>not found</html>"
        self.assertEqual(self.run_it(), (5, 0, 2))
        got = {i["title"]: (i["file"], i["url"]) for i in self.state()["items"]}
        self.assertEqual(got["AG du 1er octobre"], ("", "https://files.example.org/b.PDF"))
        self.assertEqual(got["Pourquoi nous occupons"], ("", "https://files.example.org/c.pdf"))
        self.assertTrue(got["AG du 2 novembre (2nde partie à 16h)"][0])

    def test_it_needs_an_admin_link(self):
        for link in ("", "https://univpop.fr/jussieu", f"http://127.0.0.1:{self.port}/#admin=" + "x" * 20):
            with self.assertRaises(SystemExit):
                self.run_it(link=link or "rien")
        with self.assertRaises(SystemExit):
            self.run_it(link=f"http://127.0.0.1:{self.port}/jussieu#admin=" + "x" * 20)   # nobody's link
        with self.assertRaises(SystemExit):
            self.run_it(link=self.link.replace("/jussieu#", "/nowhere#"))
        self.assertEqual(self.state()["items"], [])
