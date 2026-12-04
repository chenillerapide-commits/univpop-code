"""Universities on servers of their own: the first one of a new site, the list, a move."""
import json
import shutil
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import server
from test_wall import Base


class First(unittest.TestCase):
    def test_new_site_starts_with_the_named_university(self):
        with tempfile.TemporaryDirectory() as d:
            app = server.App(Path(d) / "a.sqlite", first=["Saclay", "MaPS (bât. 399)"])
            self.assertEqual(app.first_made, "saclay")
            self.assertEqual(app.tx(app.unis), [{"id": "saclay", "name": "Saclay"}])
            again = server.App(Path(d) / "a.sqlite", first=["Nanterre"])  # read on the first start only
            self.assertIsNone(again.first_made)
            self.assertIsNone(again.new_owner_key)
            self.assertEqual(len(again.tx(again.unis)), 1)

    def test_without_a_name_it_is_the_example(self):
        with tempfile.TemporaryDirectory() as d:
            app = server.App(Path(d) / "a.sqlite")
            self.assertEqual(app.tx(app.unis), [{"id": "jussieu", "name": "Jussieu"}])


class Links(Base):
    def test_listed_with_those_of_this_server(self):
        self.app.tx(lambda c: self.app.link(c, "Saclay", "https://saclay.univpop.fr/"))
        us = self.app.tx(self.app.unis)
        self.assertEqual([u["name"] for u in us], ["Jussieu", "Saclay"])
        self.assertEqual(us[1], {"id": "", "name": "Saclay", "url": "https://saclay.univpop.fr"})
        self.assertEqual(len(self.app.tx(self.app.here)), 1)  # the site's address still opens the only one held here
        self.app.tx(lambda c: self.app.link(c, "Saclay"))
        self.assertEqual(len(self.app.tx(self.app.unis)), 1)

    def test_rename_keeps_the_address(self):
        self.assertEqual(self.app.tx(lambda c: self.app.rename(c, "jussieu", "Sorbonne Université")), "Sorbonne Université")
        self.assertEqual(self.app.tx(self.app.unis), [{"id": "jussieu", "name": "Sorbonne Université"}])
        for bad in ("", "   "):
            with self.assertRaises(server.Err):
                self.app.tx(lambda c: self.app.rename(c, "jussieu", bad))
        with self.assertRaises(server.Err):
            self.app.tx(lambda c: self.app.rename(c, "nulle-part", "Nom"))

    def test_only_https_addresses(self):
        for bad in ("http://saclay.univpop.fr", "javascript:alert(1)", "https://a.fr/x/y", "https://a.fr/?q=1", ""):
            with self.assertRaises(server.Err):
                self.app.tx(lambda c: self.app.link(c, "Saclay", bad))
        with self.assertRaises(server.Err):
            self.app.tx(lambda c: self.app.link(c, "Personne"))


class Move(Base):
    def setUp(self):
        super().setUp()
        self.app.tx(lambda c: self.app.new_uni(c, "Saclay", ["MaPS"]))

    def test_export_holds_that_university_alone(self):
        def fill(c):
            for u in ("jussieu", "saclay"):
                c.execute("INSERT INTO classes(uni,data) VALUES(?,?)", (u, json.dumps({"title": "Cours " + u})))
                c.execute("INSERT INTO admins(uni,label,token,status,ts) VALUES(?,?,?,?,1)", (u, "Nom " + u, "t" + u, "active"))
                c.execute("INSERT INTO motions(uni,kind,target,author,ts) VALUES(?,?,1,1,1)", (u, "add"))
                c.execute("INSERT INTO acts(kind,ts,uni,author) VALUES('text',1,?,?)", (u, "Auteur " + u))
            c.execute("INSERT INTO votes VALUES(1,1,1)")
            c.execute("INSERT INTO votes VALUES(2,2,1)")
            c.execute("INSERT INTO act_votes VALUES(1,'const',1,1)")
            c.execute("INSERT INTO act_votes VALUES(2,'const',2,1)")
            c.execute("INSERT INTO asks(ts,name,contact) VALUES(1,'Ailleurs','secret@exemple.fr')")
            c.execute("INSERT INTO files VALUES('saclay',?,3,1)", ("a" * 64,))
            c.execute("INSERT INTO files VALUES('jussieu',?,3,1)", ("b" * 64,))
        self.app.tx(fill)
        self.app.files.mkdir(exist_ok=True)
        for h in ("a", "b"):
            (self.app.files / f"{h * 64}.pdf").write_bytes(b"pdf")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        out = Path(d) / "saclay.sqlite"
        server.export_uni(self.app.db_path, "saclay", out)
        raw = out.read_bytes()
        for word in (b"Cours jussieu", b"Nom jussieu", b"Auteur jussieu", b"secret@exemple.fr", b"tjussieu"):
            self.assertNotIn(word, raw)
        con = sqlite3.connect(out)
        self.assertEqual([r[0] for r in con.execute("SELECT id FROM unis")], ["saclay"])
        self.assertEqual(con.execute("SELECT id FROM classes").fetchall(), [(2,)])  # its numbers stay what they were
        self.assertEqual(con.execute("SELECT motion FROM votes").fetchall(), [(2,)])
        self.assertEqual(con.execute("SELECT act FROM act_votes").fetchall(), [(2,)])
        self.assertEqual(con.execute("SELECT count(*) FROM asks").fetchone()[0], 0)
        self.assertIsNone(con.execute("SELECT 1 FROM meta WHERE k='owner'").fetchone())
        con.close()
        self.assertEqual([f.name for f in out.with_suffix(".files").iterdir()], ["a" * 64 + ".pdf"])
        there = server.App(out)  # the new server: a new owner link, and the site's address opens Saclay
        self.assertTrue(there.new_owner_key)
        self.assertEqual(there.tx(there.here), [{"id": "saclay", "name": "Saclay"}])
        with self.assertRaises(server.Err):
            server.export_uni(self.app.db_path, "saclay", out)  # never over a file that is there
        with self.assertRaises(server.Err):
            server.export_uni(self.app.db_path, "nulle-part", out.with_name("x.sqlite"))

    def test_moved_pages_send_people_there(self):
        self.app.tx(lambda c: self.app.move(c, "saclay", "https://saclay.univpop.fr"))
        self.assertEqual([u.get("url", "") for u in self.app.tx(self.app.unis)], ["", "https://saclay.univpop.fr"])
        self.assertEqual(len(self.app.tx(self.app.here)), 1)
        app = server.App(self.app.db_path)  # read at the start
        self.assertEqual(app.away, {"saclay": "https://saclay.univpop.fr"})
        srv = server.make_server(app, port=0, quiet=True)
        import threading
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        opener = urllib.request.build_opener(Stay)
        try:
            for path, to in (("/saclay", "/saclay"), ("/saclay/calendrier", "/saclay/calendrier"),
                             ("/saclay/12?liste", "/saclay/12?liste"), ("/saclay?a=%22%3Cb%3E", "/saclay?a=%22%3Cb%3E"),
                             ("/saclay?a='x'", "/saclay")):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    opener.open(base + path)
                self.assertEqual(e.exception.code, 302)
                self.assertEqual(e.exception.headers["Location"], "https://saclay.univpop.fr" + to)
            with self.assertRaises(urllib.error.HTTPError) as e:
                opener.open(base + "/api/u/saclay/state")
            self.assertEqual(e.exception.code, 410)
            self.assertEqual(opener.open(base + "/api/u/jussieu/state").status, 200)
        finally:
            srv.shutdown()
            srv.server_close()
        self.app.tx(lambda c: self.app.move(c, "saclay"))
        self.assertEqual(server.App(self.app.db_path).away, {})


if __name__ == "__main__":
    unittest.main()
