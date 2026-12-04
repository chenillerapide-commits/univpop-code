"""Tests for what leaves the calendar in server.py: the address of one class and its preview, and the calendar files
(iCalendar) a phone's own calendar reads. Run:  python3 -m unittest -v
"""
from test_wall import Base, CLASS


class Share(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.call("POST", "/api/owner/unis/jussieu/name", {"label": "Ada", "role": "admin"}, self.owner)[1]["token"]
        more = {"type": "Cours", "notes": "Venez ; nombreux, vraiment", "contact": "a.b@exemple.org", "tbc": "1",
                "title": "Lecture collective : " + "é" * 60}
        self.app.tx(lambda c: self.app.import_classes(c, "jussieu", [dict(CLASS), dict(CLASS, date="2026-12-01", start="10:00", end="", **more)]))
        self.ids = sorted(c["id"] for c in self.call("GET", "/api/u/jussieu/state")[1]["classes"])

    def get(self, path):
        s, body = self.call("GET", path)
        return s, body if isinstance(body, bytes) else b""

    def test_a_class_has_its_own_address_and_says_what_it_is(self):
        s, page = self.get(f"/jussieu/cours/{self.ids[0]}")
        self.assertEqual(s, 200)
        self.assertIn("<title>Lecture collective · vendredi 13 novembre, 14 h 00</title>".encode(), page)
        self.assertIn('og:description" content="Amphi Amphi 1 · Camille · Univpop Jussieu"'.encode(), page)
        self.assertIn(b'/cours/', page)  # it is the calendar, which opens on that class
        self.assertNotIn(b"noindex", page)
        self.assertIn("mardi 1er décembre, 10 h 00".encode(), self.get(f"/jussieu/cours/{self.ids[1]}")[1])
        s, page = self.get("/jussieu/cours/999")  # gone: the calendar, and engines leave the address out
        self.assertEqual(s, 200)
        self.assertIn("<title>Calendrier · Jussieu</title>".encode(), page)
        self.assertIn(b"noindex", page)
        self.assertEqual(self.call("GET", "/jussieu/cours/abc")[0], 404)

    def test_the_calendar_as_a_file(self):
        s, b = self.get("/jussieu/calendrier.ics")
        self.assertEqual(s, 200)
        t = b.decode()
        self.assertTrue(t.startswith("BEGIN:VCALENDAR\r\n") and t.endswith("END:VCALENDAR\r\n"))
        self.assertTrue(all(len(l) <= 75 for l in b.split(b"\r\n")))  # long lines are folded, never inside a letter
        flat = t.replace("\r\n ", "")
        self.assertIn(f"UID:jussieu-{self.ids[1]}@univpop", flat)
        self.assertIn("DTSTART:20261201T090000Z\r\nDTEND:20261201T100000Z", flat)  # 10 h in Paris in winter; no end: one hour
        self.assertIn("SUMMARY:Lecture collective : " + "é" * 60 + " (à confirmer)", flat)
        self.assertIn("LOCATION:Amphi Amphi 1", flat)
        self.assertIn(r"DESCRIPTION:Cours\nCamille\nVenez \; nombreux\, vraiment", flat)
        self.assertNotIn("exemple.org", t)  # the contact of a class is for the admins only
        self.assertNotIn("exemple.org", self.call("GET", "/api/u/jussieu/state")[1]["classes"][1]["contact"])

    def test_one_class_as_a_file_and_only_recent_ones_in_the_whole(self):
        s, b = self.get(f"/jussieu/cours/{self.ids[0]}.ics")
        self.assertEqual((s, b.count(b"BEGIN:VEVENT")), (200, 1))
        self.assertIn(b"DTSTART:20261113T130000Z", b)
        self.assertEqual(self.call("GET", "/jussieu/cours/999.ics")[0], 404)
        self.assertEqual(self.call("GET", "/nulle-part/calendrier.ics")[0], 404)
        import datetime
        whole = lambda day: self.app.tx(lambda c: self.app.ics(c, "jussieu", today=datetime.date.fromisoformat(day))).count(b"BEGIN:VEVENT")
        self.assertEqual((whole("2026-11-20"), whole("2026-12-20"), whole("2027-01-05")), (2, 1, 0))  # a month back, no further
