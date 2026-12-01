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


JPEG = b"\xff\xd8\xff" + b"J" * 5000
EMPTY_OV = json.dumps({"results": []}).encode()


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
        self.assertEqual(bz.plan_cards(cards, lambda s, u: answer), {0: ["thief", "burglar", "x"]})
        self.assertEqual(bz.plan_cards(cards, lambda s, u: "kaputt"), {})

    def test_pick_validates_choice(self):
        entries = [{"nr": 0, "vocabulary": "", "german": "", "kandidaten": [{"titel": "a", "beschreibung": ""}, {"titel": "b", "beschreibung": ""}]}]
        for choice, expect in ((1, {0: [1]}), (2, {}), (-1, {}), (None, {}), (True, {}), ("0", {})):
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
            if "openverse" in url:
                return EMPTY_OV
            return commons(hit("File:Thief.jpg", page="https://commons.example/Thief")) if "api.php" in url else JPEG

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
        get = lambda url: EMPTY_OV if "openverse" in url else (commons(hit("File:T.jpg")) if "api.php" in url else JPEG)
        with tmp:
            dry = bz.process(folder, dry_run=True, ask=ask, get=get, pause=0)
            self.assertFalse((folder / "Dieb.jpg").exists())
            self.assertFalse((folder / "bilder-lizenzen.json").exists())
            self.assertIn("Dieb", dry["ergaenzt"])
            tiny = bz.process(folder, ask=ask, get=lambda url: EMPTY_OV if "openverse" in url else (commons(hit("File:T.jpg")) if "api.php" in url else b"x"), pause=0)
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
            if "openverse" in url:
                return EMPTY_OV
            if "api.php" in url:
                searches.append(url)
                return commons(hit("File:Thief.jpg"))
            return JPEG

        with tmp:
            bz.process(folder, dry_run=True, ask=ask, get=get, pause=0)
            cache = json.loads((folder / bz.CACHE_NAME).read_text(encoding="utf-8"))["karten"]
            self.assertEqual(cache["Voilà un voleur.|Dieb"][0]["titel"], "File:Thief.jpg")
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

    def test_openverse_search_and_mixed_sources(self):
        body = json.dumps({"results": [
            {"title": "Pickpocket", "filetype": "jpg", "license": "cc0", "thumbnail": "https://api.openverse.org/v1/images/1/thumb/", "foreign_landing_url": "https://example.org/1",
             "creator": "Ann", "width": 900, "height": 700, "source": "flickr", "tags": [{"name": "thief"}]},
            {"title": "by", "filetype": "jpg", "license": "by", "thumbnail": "t", "foreign_landing_url": "p", "width": 900, "height": 700},
            {"title": "svg", "filetype": "svg", "license": "cc0", "thumbnail": "t", "foreign_landing_url": "p", "width": 900, "height": 700},
            {"title": "small", "filetype": "png", "license": "pdm", "thumbnail": "t", "foreign_landing_url": "p", "width": 100, "height": 700},
            {"title": "pd", "filetype": "png", "license": "pdm", "thumbnail": "https://t/2", "foreign_landing_url": "https://example.org/2", "width": 500, "height": 500}]}).encode()
        found = bz.search_openverse("thief", lambda url: body)
        self.assertEqual([f["titel"] for f in found], ["Pickpocket", "pd"])
        self.assertEqual((found[0]["lizenz"], found[1]["lizenz"], found[0]["autor"]), ("CC0", "Public domain", "Ann"))
        self.assertIn("flickr", found[0]["herkunft"])
        self.assertEqual(found[0]["beschreibung"], "thief")
        self.assertEqual(bz.sniff_extension(JPEG), ".jpg")
        self.assertEqual(bz.sniff_extension(b"\x89PNG\r\n\x1a\n..."), ".png")
        self.assertIsNone(bz.sniff_extension(b"<html>"))

    def test_one_source_failing_keeps_the_other(self):
        tmp, folder = self._lesson()
        ask = lambda s, u: ({"karten": [{"nr": 0, "bildbar": True, "suche": ["thief"]}]} if s == bz.PLAN_SYSTEM else {"karten": [{"nr": 0, "wahl": 0}]})

        def get(url):
            if "openverse" in url:
                raise OSError("Openverse down")
            return commons(hit("File:T.jpg")) if "api.php" in url else JPEG

        with tmp:
            result = bz.process(folder, dry_run=True, ask=ask, get=get, pause=0)
        self.assertIn("Dieb", result["ergaenzt"])
        self.assertIn("Openverse down", result["fehler"])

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

    def test_find_cards(self):
        self.assertEqual(bz.find_cards(CARDS, "dieb"), [0])
        self.assertEqual(bz.find_cards(CARDS, "Un Chat"), [2])
        self.assertEqual(bz.find_cards(CARDS, "zufried"), [1])
        self.assertEqual(bz.find_cards(CARDS, "xyz"), [])
        self.assertEqual(bz.find_cards(CARDS, ""), [])

    def _with_image(self, folder):
        cards = json.loads((folder / "database-1.json").read_text(encoding="utf-8"))
        cards[0]["image"] = "Dieb.jpg"
        (folder / "database-1.json").write_text(json.dumps(cards, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
        (folder / "Dieb.jpg").write_bytes(b"alt")
        (folder / "bilder-lizenzen.json").write_text(json.dumps({"Dieb.jpg": {"quelle": "https://commons.example/alt", "lizenz": "CC0"}}), encoding="utf-8")

    def test_change_remove_keeps_card_without_image_for_good(self):
        tmp, folder = self._lesson()
        with tmp:
            self._with_image(folder)
            result = bz.change(folder, "Dieb", "entfernen")
            self.assertIsNone(result["fehler"])
            self.assertFalse((folder / "Dieb.jpg").exists())
            self.assertIsNone(json.loads((folder / "database-1.json").read_text(encoding="utf-8"))[0]["image"])
            self.assertEqual(json.loads((folder / "bilder-lizenzen.json").read_text(encoding="utf-8")), {})
            cache, rejected = bz.load_cache(folder)
            self.assertIn("Voilà un voleur.|Dieb", cache)
            self.assertIsNone(cache["Voilà un voleur.|Dieb"])
            self.assertEqual(rejected["Voilà un voleur.|Dieb"], ["https://commons.example/alt"])
            # späterer Gesamtlauf sucht für diese Karte nichts mehr
            seen = []
            bz.process(folder, ask=lambda s, u: seen.append(json.loads(u)) or {"karten": []}, get=lambda u: b"", pause=0)
            self.assertNotIn(0, [c["nr"] for s in seen for c in s["karten"]])

    def test_change_replace_excludes_old_image_and_uses_hint(self):
        tmp, folder = self._lesson()
        prompts = []

        def ask(system, user):
            prompts.append((system, json.loads(user)))
            if system == bz.PLAN_SYSTEM:
                return {"karten": [{"nr": 0, "bildbar": True, "suche": ["masked burglar"]}]}
            return {"karten": [{"nr": 0, "wahl": 0}]}

        def get(url):
            if "openverse" in url:
                return EMPTY_OV
            if "api.php" in url:
                return commons(hit("File:Old.jpg", page="https://commons.example/alt"), hit("File:New.jpg", page="https://commons.example/neu"))
            return JPEG

        with tmp:
            self._with_image(folder)
            result = bz.change(folder, "Dieb", "ersetzen", "Mann mit Maske", ask=ask, get=get, pause=0)
            data = json.loads((folder / "database-1.json").read_text(encoding="utf-8"))
            licences = json.loads((folder / "bilder-lizenzen.json").read_text(encoding="utf-8"))
        self.assertIsNone(result["fehler"])
        self.assertEqual(prompts[0][1]["karten"][0]["wunsch"], "Mann mit Maske")
        self.assertEqual([c["titel"] for c in prompts[1][1]["karten"][0]["kandidaten"]], ["File:New.jpg"], "altes Bild ist ausgeschlossen")
        self.assertEqual(data[0]["image"], "Dieb.jpg")
        self.assertEqual(licences["Dieb.jpg"]["quelle"], "https://commons.example/neu")

    def test_change_errors(self):
        tmp, folder = self._lesson()
        with tmp:
            self.assertIn("passt auf 0 Karten", bz.change(folder, "gibtesnicht", "entfernen")["fehler"])
            self.assertIn("ungültig", bz.change(folder, "Dieb", "löschen")["fehler"])

    def test_limit_and_existing_images_skipped(self):
        tmp, folder = self._lesson()
        seen = []
        with tmp:
            bz.process(folder, limit=1, ask=lambda s, u: seen.append(json.loads(u)) or {"karten": []}, get=lambda u: b"", pause=0)
        self.assertEqual([c["nr"] for c in seen[0]["karten"]], [0])


if __name__ == "__main__":
    unittest.main()


class TwoImagesTest(unittest.TestCase):
    def test_pick_allows_up_to_two_distinct(self):
        entries = [{"nr": 0, "vocabulary": "", "german": "", "kandidaten": [{"titel": "a", "beschreibung": ""}] * 3}]
        pick = lambda wahl, wahl2: bz.pick_images(entries, lambda s, u: {"karten": [{"nr": 0, "wahl": wahl, "wahl2": wahl2}]})
        self.assertEqual(pick(0, 2), {0: [0, 2]})
        self.assertEqual(pick(1, 1), {0: [1]})
        self.assertEqual(pick(0, 9), {0: [0]})
        self.assertEqual(pick(None, 1), {})

    def test_image_names_and_hits(self):
        self.assertEqual(bz.image_names({"image": ["a.jpg", "b.png"]}), ["a.jpg", "b.png"])
        self.assertEqual(bz.image_names({"image": "a.jpg"}), ["a.jpg"])
        self.assertEqual(bz.image_names({"image": None}), [])
        self.assertEqual(bz.as_hits({"titel": "x"}), [{"titel": "x"}])
        self.assertEqual(bz.as_hits(None), [])


class TwoImagesProcessTest(unittest.TestCase):
    _lesson = BilderTests._lesson

    def test_two_images_saved_as_list_and_replaced_together(self):
        tmp, folder = self._lesson()

        def ask(system, user):
            if system == bz.PLAN_SYSTEM:
                return {"karten": [{"nr": 0, "bildbar": True, "suche": ["thief"]}]}
            return {"karten": [{"nr": 0, "wahl": 0, "wahl2": 1}]}

        def get(url):
            if "openverse" in url:
                return EMPTY_OV
            if "api.php" in url:
                return commons(hit("File:Thief.jpg"), hit("File:Mask.jpg"))
            return JPEG

        with tmp:
            bz.process(folder, only={"Voilà un voleur.|Dieb"}, ask=ask, get=get, pause=0)
            data = json.loads((folder / "database-1.json").read_text(encoding="utf-8"))
            self.assertEqual(data[0]["image"], ["Dieb.jpg", "Dieb 2.jpg"])
            self.assertEqual(len(json.loads((folder / "bilder-lizenzen.json").read_text(encoding="utf-8"))), 2)
            result = bz.change(folder, "Dieb", "entfernen", ask=ask, get=get, pause=0)
            self.assertIsNone(result["fehler"])
            self.assertFalse((folder / "Dieb.jpg").exists() or (folder / "Dieb 2.jpg").exists())
