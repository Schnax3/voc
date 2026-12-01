import json
import tempfile
import unittest
from pathlib import Path

from scripts import bilder_zuordnen as bz

CARDS = [
    {"french": "Voilà un voleur.", "german": "Dieb", "vocabulary": "un voleur", "image": None, "audio": None},
    {"french": "Il est content.", "german": "zufrieden", "vocabulary": "content", "image": None, "audio": None},
    {"french": "J'aime les chats.", "german": "Katze", "vocabulary": "un chat", "image": "Katze.jpg", "audio": None},
]


def hit(title, licence="Public domain", mime="image/jpeg", page=None, w=800, h=600):
    return {"pageid": 1, "title": title, "index": 1, "imageinfo": [{
        "thumburl": "https://upload.example/" + title.replace(" ", "_"), "descriptionurl": page or "https://commons.example/" + title,
        "mime": mime, "width": w, "height": h,
        "extmetadata": {"LicenseShortName": {"value": licence}, "Artist": {"value": "<b>Jo</b>"}, "ImageDescription": {"value": "A <i>thief</i>"}}}]}


def commons(*pages):
    return json.dumps({"query": {"pages": {str(i): p for i, p in enumerate(pages)}}}).encode()


class BilderTests(unittest.TestCase):
    def test_license_filter(self):
        for ok in ("Public domain", "CC0", "PD-old-70", "pd", "Public Domain Mark"):
            self.assertTrue(bz.free_license(ok), ok)
        for bad in ("CC BY-SA 4.0", "CC BY 2.0", "GFDL", "Fair use", "", "Copyrighted free use"):
            self.assertFalse(bz.free_license(bad), bad)

    def test_safe_name(self):
        self.assertEqual(bz.safe_name('à qc./qn: "x"?'), "à qc.-qn x")
        self.assertEqual(bz.safe_name("..."), "bild")

    def test_search_filters_license_mime_size(self):
        body = commons(hit("File:ok.jpg"), hit("File:by.jpg", "CC BY-SA 4.0"), hit("File:x.svg", mime="image/svg+xml"),
                       hit("File:small.jpg", w=200, h=900), hit("File:png.png", "CC0", "image/png"))
        found = bz.search_commons("thief", lambda url: body)
        self.assertEqual([f["titel"] for f in found], ["File:ok.jpg", "File:png.png"])
        self.assertEqual(found[0]["autor"], "Jo")
        self.assertEqual(found[0]["beschreibung"], "A thief")

    def test_plan_only_valid_and_bildbar(self):
        cards = [{"nr": 0, "vocabulary": "un voleur", "french": "", "german": "Dieb"}, {"nr": 1, "vocabulary": "content", "french": "", "german": "zufrieden"}]
        answer = {"karten": [{"nr": 0, "bildbar": True, "suche": ["thief", "burglar", "x"]}, {"nr": 1, "bildbar": False, "suche": ["happy"]},
                             {"nr": 7, "bildbar": True, "suche": ["x"]}, {"nr": 0, "bildbar": "ja", "suche": []}]}
        self.assertEqual(bz.plan_cards(cards, lambda s, u: answer), {0: ["thief", "burglar"]})
        self.assertEqual(bz.plan_cards(cards, lambda s, u: "kaputt"), {})

    def test_pick_validates_choice(self):
        entries = [{"nr": 0, "vocabulary": "", "german": "", "kandidaten": [{"titel": "a", "beschreibung": ""}, {"titel": "b", "beschreibung": ""}]}]
        for choice, expect in ((1, {0: 1}), (2, {}), (-1, {}), (None, {}), (True, {}), ("0", {})):
            self.assertEqual(bz.pick_images(entries, lambda s, u, c=choice: {"karten": [{"nr": 0, "wahl": c}]}), expect, choice)

    def _lesson(self):
        tmp = tempfile.TemporaryDirectory()
        folder = Path(tmp.name)
        (folder / "database-1.json").write_text(json.dumps(CARDS, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
        (folder / "Katze.jpg").write_bytes(b"x")
        return tmp, folder

    def test_full_run_writes_image_and_licence(self):
        tmp, folder = self._lesson()
        asks = []

        def ask(system, user):
            asks.append(system)
            if system == bz.PLAN_SYSTEM:
                return {"karten": [{"nr": 0, "bildbar": True, "suche": ["thief"]}, {"nr": 1, "bildbar": False, "suche": []}]}
            return {"karten": [{"nr": 0, "wahl": 0}]}

        def get(url):
            return commons(hit("File:Thief.jpg", page="https://commons.example/Thief")) if "api.php" in url else b"J" * 5000

        with tmp:
            result = bz.process(folder, ask=ask, get=get, pause=0)
            data = json.loads((folder / "database-1.json").read_text(encoding="utf-8"))
            licences = json.loads((folder / "bilder-lizenzen.json").read_text(encoding="utf-8"))
            self.assertTrue((folder / "Dieb.jpg").is_file())
        self.assertEqual((data[0]["image"], data[1]["image"], data[2]["image"]), ("Dieb.jpg", None, "Katze.jpg"))
        self.assertEqual(licences["Dieb.jpg"]["quelle"], "https://commons.example/Thief")
        self.assertEqual(licences["Dieb.jpg"]["lizenz"], "Public domain")
        self.assertEqual(result["ohne_bild"], 2)
        self.assertEqual(result["nicht_bildbar"], 1)
        self.assertEqual(len(asks), 2)

    def test_dry_run_and_failures_write_nothing(self):
        tmp, folder = self._lesson()
        ask = lambda s, u: ({"karten": [{"nr": 0, "bildbar": True, "suche": ["thief"]}]} if s == bz.PLAN_SYSTEM else {"karten": [{"nr": 0, "wahl": 0}]})
        get = lambda url: commons(hit("File:T.jpg")) if "api.php" in url else b"J" * 5000
        with tmp:
            dry = bz.process(folder, dry_run=True, ask=ask, get=get, pause=0)
            self.assertFalse((folder / "Dieb.jpg").exists())
            self.assertFalse((folder / "bilder-lizenzen.json").exists())
            self.assertIn("Dieb", dry["ergaenzt"])
            tiny = bz.process(folder, ask=ask, get=lambda url: commons(hit("File:T.jpg")) if "api.php" in url else b"x", pause=0)
            self.assertEqual(tiny["ergaenzt"], {})
            self.assertIsNone(json.loads((folder / "database-1.json").read_text(encoding="utf-8"))[0]["image"])

            def boom(s, u):
                raise RuntimeError("Gemini 503")

            err = bz.process(folder, ask=boom, get=get, pause=0, fresh=True)
        self.assertIn("Gemini 503", err["fehler"])

    def test_dry_run_proposals_are_remembered_and_reused(self):
        tmp, folder = self._lesson()
        asks = []

        def ask(system, user):
            asks.append(system)
            if system == bz.PLAN_SYSTEM:
                return {"karten": [{"nr": 0, "bildbar": True, "suche": ["thief"]}, {"nr": 1, "bildbar": False, "suche": []}]}
            return {"karten": [{"nr": 0, "wahl": 0}]}

        searches = []

        def get(url):
            if "api.php" in url:
                searches.append(url)
                return commons(hit("File:Thief.jpg"))
            return b"J" * 5000

        with tmp:
            bz.process(folder, dry_run=True, ask=ask, get=get, pause=0)
            cache = json.loads((folder / bz.CACHE_NAME).read_text(encoding="utf-8"))["karten"]
            self.assertEqual(cache["Voilà un voleur.|Dieb"]["titel"], "File:Thief.jpg")
            self.assertIsNone(cache["Il est content.|zufrieden"], "nicht abbildbar wird auch gemerkt")
            self.assertEqual((len(asks), len(searches)), (2, 1))
            self.assertFalse((folder / "Dieb.jpg").exists())
            # zweiter Lauf (echt): keine KI-Anfrage, keine Suche, nur Download
            result = bz.process(folder, ask=lambda s, u: self.fail("keine KI-Anfrage erwartet"), get=get, pause=0)
            self.assertEqual((len(asks), len(searches)), (2, 1))
            self.assertTrue((folder / "Dieb.jpg").is_file())
            self.assertEqual(result["gemerkt"], 2)
            data = json.loads((folder / "database-1.json").read_text(encoding="utf-8"))
            self.assertEqual(data[0]["image"], "Dieb.jpg")
            cache = json.loads((folder / bz.CACHE_NAME).read_text(encoding="utf-8"))["karten"]
            self.assertNotIn("Voilà un voleur.|Dieb", cache, "umgesetzte Vorschläge werden aus dem Zwischenspeicher entfernt")
            # Vorschlag per Hand ablehnen (null): wird nicht heruntergeladen
            (folder / "database-1.json").write_text(json.dumps(CARDS, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
            (folder / "Dieb.jpg").unlink()
            (folder / bz.CACHE_NAME).write_text(json.dumps({"karten": {"Voilà un voleur.|Dieb": None}}), encoding="utf-8")
            result = bz.process(folder, ask=lambda s, u: self.fail("keine KI-Anfrage erwartet") if False else {"karten": []}, get=get, pause=0)
            self.assertFalse((folder / "Dieb.jpg").exists())

    def test_failed_search_is_not_remembered_as_no_image(self):
        tmp, folder = self._lesson()
        ask = lambda s, u: {"karten": [{"nr": 0, "bildbar": True, "suche": ["thief"]}]} if s == bz.PLAN_SYSTEM else {"karten": []}

        def get(url):
            raise OSError("Netz weg")

        with tmp:
            result = bz.process(folder, ask=ask, get=get, pause=0)
            cache = json.loads((folder / bz.CACHE_NAME).read_text(encoding="utf-8"))["karten"]
        self.assertNotIn("Voilà un voleur.|Dieb", cache)
        self.assertIn("Netz weg", result["fehler"])

    def test_limit_and_existing_images_skipped(self):
        tmp, folder = self._lesson()
        seen = []
        with tmp:
            bz.process(folder, limit=1, ask=lambda s, u: seen.append(json.loads(u)) or {"karten": []}, get=lambda u: b"", pause=0)
        self.assertEqual([c["nr"] for c in seen[0]["karten"]], [0])


if __name__ == "__main__":
    unittest.main()
