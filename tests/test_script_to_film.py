"""The tool against a stand-in for the Studio API, on this computer: no key, no film, nothing charged.

    python3 -m unittest discover tests
"""

import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]

import script_to_film as tool  # noqa: E402
import stand_in  # noqa: E402
import update_prices  # noqa: E402

LOAF = ROOT / "examples" / "half-a-loaf.fountain"
SHIFT = ROOT / "examples" / "the-early-shift.fountain"
ASKED = ("--seconds", "60", "--aspect", "9:16", "--resolution", "1080p")

FDX = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<FinalDraft DocumentType="Script" Template="No" Version="5">
  <Content>
    <Paragraph Type="Scene Heading"><SceneProperties Page="1"><Summary><Paragraph><Text>A summary.</Text></Paragraph></Summary></SceneProperties><Text>int. bakery - evening</Text></Paragraph>
    <Paragraph Type="Action"><ScriptNote ID="1"><Paragraph><Text>A note.</Text></Paragraph></ScriptNote><Text>Ruth wipes the </Text><Text Style="Bold">counter</Text><Text>. Café &amp; clock.</Text></Paragraph>
    <Paragraph Type="Character"><Text>Ruth</Text></Paragraph>
    <Paragraph Type="Parenthetical"><Text>(to the loaf)</Text></Paragraph>
    <Paragraph Type="Dialogue"><Text>One left.</Text></Paragraph>
    <Paragraph><DualDialogue>
      <Paragraph Type="Character"><Text>Ruth</Text></Paragraph><Paragraph Type="Dialogue"><Text>Yes?</Text></Paragraph>
      <Paragraph Type="Character"><Text>Tom</Text></Paragraph><Paragraph Type="Dialogue"><Text>Hello.</Text></Paragraph>
    </DualDialogue></Paragraph>
  </Content>
  <TitlePage><HeaderAndFooter><Header><Paragraph><Text>Page 1</Text></Paragraph></Header></HeaderAndFooter>
    <Content><Paragraph><Text/></Paragraph><Paragraph><Text>Half a Loaf</Text></Paragraph></Content></TitlePage>
  <ElementSettings Type="Scene Heading"><FontSpec Style="AllCaps"/></ElementSettings>
  <ElementSettings Type="Character"><FontSpec Style="AllCaps"/></ElementSettings>
  <ElementSettings Type="Action"><FontSpec Style=""/></ElementSettings>
</FinalDraft>"""
FDX_READS = "Half a Loaf\n\nINT. BAKERY - EVENING\n\nRuth wipes the counter. Café & clock.\n\nRUTH\n(to the loaf)\nOne left.\n\nRUTH\nYes?\n\nTOM\nHello."

RELATIONS = """<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>"""
WORD = """<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><w:body>
<w:p><w:pPr><w:tabs><w:tab w:pos="720"/></w:tabs></w:pPr><w:r><w:t>INT. BAKERY - EVENING</w:t></w:r></w:p><w:p/>
<w:p><w:r><w:t xml:space="preserve">Ruth wipes </w:t></w:r><w:del><w:r><w:delText>the table</w:delText><w:br/></w:r></w:del><w:moveFrom><w:r><w:t>the window</w:t></w:r></w:moveFrom><w:ins><w:r><w:t>the counter</w:t></w:r></w:ins><w:r><w:t>.</w:t><w:br/><w:t>She waits.</w:t></w:r></w:p>
<w:p><w:pPr><w:tabs><w:tab w:pos="720"/></w:tabs></w:pPr><w:r><w:instrText>HYPERLINK "https://example.com"</w:instrText></w:r><w:r><w:tab/><w:t>RUTH</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Picture</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Sound</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p><w:r><w:t>The shelf</w:t></w:r></w:p><w:p><w:r><w:t>and the clock</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>A tick</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
<w:p><w:r><mc:AlternateContent><mc:Choice><w:txbxContent><w:p><w:r><w:t>In a box</w:t></w:r></w:p></w:txbxContent></mc:Choice><mc:Fallback><w:p><w:r><w:t>In a box</w:t></w:r></w:p></mc:Fallback></mc:AlternateContent></w:r></w:p>
<m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath></w:body></w:document>"""
WORD_READS = "INT. BAKERY - EVENING\n\nRuth wipes the counter.\nShe waits.\n\tRUTH\nPicture | Sound\nThe shelf and the clock | A tick\nIn a box"


def docx(document=WORD, relations=RELATIONS, packed=zipfile.ZIP_DEFLATED) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", packed) as box:
        box.writestr("_rels/.rels", relations)
        if document is not None:
            box.writestr("word/document.xml", document)
    return file.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.folder)

    def write(self, name: str, what) -> pathlib.Path:
        path = self.folder / name
        path.write_bytes(what if isinstance(what, bytes) else what.encode())
        return path


class Reading(Case):
    def refused(self, name: str, what, words: str) -> None:
        with self.assertRaisesRegex(tool.Stop, words):
            tool.read_script(self.write(name, what))

    def test_text_is_read_whole_and_as_written(self):
        text = "Title: Héllo\r\n\r\nINT. ROOM - DAY\r\n\r\n[[a note]] /* cut? */ 面包 🥖  two  spaces"
        same = text.replace("\r\n", "\n")
        for name, raw in (("a.fountain", text.encode()), ("a.txt", b"\xef\xbb\xbf" + text.encode()), ("a.md", text.encode("utf-16")), ("A.TXT", same.encode())):
            with self.subTest(name):
                self.assertEqual(tool.read_script(self.write(name, raw)), same)

    def test_final_draft_reads_as_its_pages_do(self):
        self.assertEqual(tool.read_script(self.write("a.fdx", FDX)), FDX_READS)

    def test_word_reads_as_the_document_does(self):
        self.assertEqual(tool.read_script(self.write("a.docx", docx())), WORD_READS)
        strict = WORD.replace("http://schemas.openxmlformats.org/wordprocessingml/2006/main", "http://purl.oclc.org/ooxml/wordprocessingml/main")
        self.assertEqual(tool.read_script(self.write("a.docx", docx(strict))), WORD_READS)

    def test_xml_that_defines_entities_is_refused_before_it_is_read(self):
        grows = '<!DOCTYPE x [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;">]>'
        reaches = '<!DOCTYPE x [<!ENTITY c SYSTEM "file:///etc/passwd">]>'
        for doctype in (grows, reaches, '<!DOCTYPE x SYSTEM "http://127.0.0.1:9/x.dtd">'):
            with self.subTest(doctype[:40]):
                self.refused("a.fdx", FDX.replace("<FinalDraft", doctype + "<FinalDraft").replace("One left.", "&c;"), "DOCTYPE")
                self.refused("a.docx", docx(WORD.replace("<w:document", doctype + "<w:document").replace("She waits.", "&c;")), "DOCTYPE")
                self.refused("a.docx", docx(relations=RELATIONS.replace("<Relationships", doctype + "<Relationships")), "DOCTYPE")

    def test_a_file_that_is_too_large_or_unpacks_too_large_is_refused(self):
        self.refused("a.txt", b"a" * (tool.MOST_BYTES + 1), "larger than 20 MB")
        bomb = docx(WORD.replace("She waits.", " " * (tool.MOST_BYTES * 3)))
        self.assertLess(len(bomb), 1 << 20)
        self.refused("a.docx", bomb, "unpacks to more than 20 MB")

    def test_a_paragraph_that_never_ends_is_not_read_to_its_end(self):
        for name, what in (
            ("a.docx", docx(WORD.replace("<w:t>She waits.</w:t>", "<w:t>a</w:t>" * 200_000))), ("a.docx", docx(WORD.replace("<w:t>She waits.</w:t>", "<w:tab/>" * 200_000))),
            ("a.fdx", FDX.replace("<Text>One left.</Text>", "<Text>a</Text>" * 200_000)), ("a.fdx", FDX.replace("One left.", "\n" * 200_000)),
        ):
            with self.subTest(what[:20]):
                self.refused(name, what, f"{name} has one paragraph of more than 64,000 characters")
        whole = WORD.partition("<w:p>")[0] + "<w:p>" + "<w:t>ab</w:t>" * 32_000 + "</w:p></w:body></w:document>"
        self.assertEqual(tool.read_script(self.write("a.docx", docx(whole))), "ab" * 32_000)

    def test_a_damaged_or_foreign_file_is_named(self):
        self.refused("a.fdx", "<FinalDraft><Content>" + "<Paragraph>" * 5000, "nested deeper")
        self.refused("a.fdx", FDX[:900], "is damaged")
        self.refused("a.docx", b"\xd0\xcf\x11\xe0" + b"\0" * 600, "not a Word .docx file, or it is locked")
        self.refused("a.docx", docx(None), "has no Word document in it")
        self.refused("a.docx", docx(packed=zipfile.ZIP_LZMA), "is damaged, or locked")  # Word packs in no such way
        self.assertEqual(tool.read_script(self.write("a.docx", docx(packed=zipfile.ZIP_STORED))), WORD_READS)
        self.refused("a.docx", docx(relations=RELATIONS.replace("word/document.xml", "../../etc/passwd")), "has no Word document in it")
        self.refused("a.pdf", b"%PDF-1.7", r"reads \.fountain, \.txt, \.md, \.fdx and \.docx")
        self.refused("a.txt", "café".encode("latin-1"), "not UTF-8")
        self.refused("a.txt", b"a\0b", "not a text file")
        self.refused("a.txt", " \n ", "no text in it")
        with self.assertRaisesRegex(tool.Stop, "There is no file"):
            tool.read_script(self.folder / "none.txt")

    def test_a_script_longer_than_one_film_takes_is_never_cut(self):
        self.assertEqual(len(tool.read_script(self.write("a.txt", "a" * 64_000))), 64_000)
        self.refused("a.txt", "a" * 64_001, "64,001 characters, and one film takes 64,000. Nothing is cut here")
        self.refused("a.txt", "🥖" * 32_001, "64,002 characters")


class Filming(Case):
    def setUp(self):
        super().setUp()
        here = stand_in.StandIn()
        self.addCleanup(here.close)
        self.studio, self.address = here.studio, here.address
        for each in (
            mock.patch.object(tool, "API", self.address + "/v1"),
            mock.patch.object(tool, "PRICE_PAGE", self.address + "/pricing"),
            mock.patch.object(tool.time, "sleep"),
            mock.patch.object(sys, "argv", ["script_to_film.py"]),
            mock.patch.dict(os.environ, {"LOOPLING_API_KEY": stand_in.KEY}),
        ):
            each.start()
            self.addCleanup(each.stop)

    def run_it(self, *words, typed: "str | None" = ""):  # (None: there is no input at all)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(sys, "stdin", None if typed is None else io.StringIO(typed)):
            code = tool.main([str(word) for word in words])
        return code, out.getvalue(), err.getvalue()

    def films(self):
        return list(self.studio.films.values())

    def sent(self, what: str) -> list:
        return [json.loads(raw) for method, path, _, raw in self.studio.calls if method == "POST" and path.endswith(what)]

    # ---- the way through

    def test_yes_makes_the_film_and_saves_it(self):
        code, out, err = self.run_it(LOAF, "--seconds", "60", "--aspect", "9:16", typed="720\nyes\n")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("half-a-loaf.fountain: 985 characters, about 0.8 screenplay pages.", out)
        self.assertRegex(out, r"720p +\$18\.00 +\$0\.30 a second\n +1080p +\$27\.00 +\$0\.45 a second")
        self.assertEqual(self.sent("/films"), [{"brief": LOAF.read_text(encoding="utf-8").strip(), "seconds": 60, "aspect_ratio": "9:16", "resolution": "720p", "max_price_usd": 0}])
        self.assertIn('RUTH: "Six o\'clock. After six it\'s half price."', out)
        self.assertIn("The price of this film: $18.00. 60 seconds at $0.30 a second. 9:16, 720p.", out)
        self.assertEqual(self.sent("/approve"), [{"script_version": 1}])
        self.assertLess(out.index("The price of this film"), out.index("Approved. $18.00 is held"))
        self.assertIn("Saved half-a-loaf.mp4, 0.1 MB. Charged $18.00.", out)
        self.assertEqual((self.folder / "half-a-loaf.mp4").read_bytes(), stand_in.mp4(self.films()[0]))
        self.assertEqual(os.listdir(self.folder), ["half-a-loaf.mp4"])
        self.assertIn("Each spoken line was checked against the script, and none is heard otherwise.", out)
        self.assertIn(f"python3 script_to_film.py next.fountain --aspect 9:16 --resolution 720p --continues {self.films()[0]['id']}", out)

    def test_no_turns_the_script_down_and_nothing_is_charged(self):
        code, out, err = self.run_it(LOAF, *ASKED, typed="maybe\nno\n")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.sent("/cancel"), [{"max_charge_usd": 0}])
        self.assertEqual(self.sent("/approve"), [])
        self.assertEqual((self.films()[0]["status"], self.films()[0]["charged_usd"]), ("cancelled", 0))
        self.assertIn("Turned down. Nothing was charged.", out)

    def test_no_answer_is_neither_a_yes_nor_a_no(self):
        for typed in ("", "\n", "y\n", "ok\nsure\n", None):
            with self.subTest(typed):
                code, _, err = self.run_it(LOAF, *ASKED, typed=typed)
                self.assertEqual((code, self.films()[0]["status"], len(self.films())), (1, "awaiting_approval", 1))
                self.assertIn(f"Make it:       python3 script_to_film.py --resume {self.films()[0]['id']} --approve 1 --out half-a-loaf.mp4", err)
        self.assertEqual(self.sent("/approve") + self.sent("/cancel"), [])

    @unittest.skipIf(os.name == "nt", "this terminal is one of Linux and macOS")
    def test_a_yes_typed_before_the_question_is_not_taken_for_it(self):
        import pty

        screen, keyboard = pty.openpty()
        self.addCleanup(os.close, screen)
        self.addCleanup(os.close, keyboard)
        os.write(screen, b"yes\n")  # nothing is on the screen yet
        env, seen = {**os.environ, "LOOPLING_API_BASE": self.address + "/v1", "LOOPLING_POLL_SECONDS": "0"}, ""
        with subprocess.Popen([sys.executable, ROOT / "script_to_film.py", LOAF, *ASKED], stdin=keyboard, stdout=subprocess.PIPE, text=True, env=env, cwd=self.folder) as run:
            while not seen.endswith("Type yes or no: "):
                seen += run.stdout.read(1)
            self.assertEqual(self.sent("/approve"), [])
            os.write(screen, b"no\n")
            self.assertIn("Turned down. Nothing was charged.", run.stdout.read())
        self.assertEqual((self.sent("/approve"), self.films()[0]["status"]), ([], "cancelled"))

    def test_a_quote_stops_at_the_script_and_its_price(self):
        code, out, err = self.run_it(LOAF, *ASKED, "--quote")
        film = self.films()[0]
        self.assertEqual((code, err, film["status"]), (0, "", "awaiting_approval"))
        self.assertIn("Nothing is made and nothing is charged. The script waits for you until", out)
        code, out, _ = self.run_it("--resume", film["id"], "--approve", "1")
        self.assertEqual((code, film["status"]), (0, "delivered"))
        self.assertNotIn("Shot 1, at", out)  # read already
        self.assertEqual(os.listdir(self.folder), ["half-a-loaf.mp4"])  # no name was given: the script's title is one

    def test_only_the_script_that_was_read_is_approved(self):
        self.run_it(LOAF, *ASKED, "--quote")
        film = self.films()[0]
        self.studio.change(film, {"notes": "The clock is on the left."})
        code, out, err = self.run_it("--resume", film["id"], "--approve", "1")
        self.assertEqual((code, film["status"]), (1, "awaiting_approval"))
        self.assertIn("shooting script, version 2", out)
        self.assertIn("Your last change is written into version 2.", out)
        self.assertIn("The script is at version 2 now, not 1. Read it above.", err)

        self.studio.rewrites = 1  # and now it changes between the question and the yes
        code, out, _ = self.run_it("--resume", film["id"], typed="yes\nno\n")
        self.assertIn("This film’s script is at version 3, not 2. Nothing was approved.", out)
        self.assertIn("shooting script, version 3", out)
        self.assertEqual((code, film["status"]), (0, "cancelled"))

    def test_a_script_without_the_last_change_says_so_before_the_yes(self):
        self.run_it(LOAF, *ASKED, "--quote")
        film = self.films()[0]
        self.assertNotIn("your last change", self.run_it("--resume", film["id"], "--quote")[1].lower())
        change = {"id": "chg_1", "notes": [], "status": "applied", "script_version": 1, "left_out": [{"note": "Make it pop.", "message": "The studio could not tell what to change."}]}
        film["changes"] = [change]
        out = self.run_it("--resume", film["id"], "--quote")[1]
        self.assertIn('Not in this script, from your last change: "Make it pop." (The studio could not tell what to change.)', out)
        self.assertNotIn("is written into", out)
        film["awaiting_approval"].update(reason="change_not_applied", message="This script does not have your last change.")
        self.assertIn("This script does not have your last change.", self.run_it("--resume", film["id"], "--quote")[1])
        film["awaiting_approval"]["reason"] = "over_ceiling"
        change.update(status="kept_for_film", left_out=[])
        self.assertIn("Your last change goes to the studio with the film.", self.run_it("--resume", film["id"], "--quote")[1])

    def test_a_finished_film_whose_change_waits_at_a_price_says_so(self):
        self.run_it(LOAF, *ASKED, typed="yes\n")
        film = self.films()[0]
        self.studio.change(film, {"notes": ["Shot 1 again, from the door.", "The music lower."], "max_price_usd": 0})
        code, out, err = self.run_it("--resume", film["id"], "--out", "new.mp4")
        self.assertEqual((code, err, film["status"], film["charged_usd"]), (0, "", "delivered", 27.0))
        self.assertRegex(out, r"Saved new\.mp4, .*\nThe new footage of your change is \$\d+\.\d\d\. Waiting for your approval of the price: ")
        self.assertIn("Turned down. Nothing was charged.", self.run_it("--resume", film["id"], "--cancel")[1])
        self.assertEqual((film["status"], film["changes"][0]["status"]), ("delivered", "cancelled"))
        self.assertNotIn("The new footage of your change", self.run_it("--resume", film["id"], "--out", "new.mp4")[1])

    def test_a_new_cut_is_saved_beside_the_first_and_the_last_one_is_waited_for(self):
        self.run_it(LOAF, *ASKED, typed="yes\n")
        film = self.films()[0]
        first = stand_in.mp4(film)
        self.studio.change(film, {"notes": ["Shot 1 again, from the door.", "The music lower."], "max_price_usd": 0})
        self.studio.approve(film, {}, None)  # while its free note is being made: the paid cut is made after that one
        self.assertEqual((film["status"], film["changes"][0]["status"], film["changes"][0]["new_footage"]["answer"]), ("making", "making", "approved"))
        code, out, err = self.run_it("--resume", film["id"], "--out", "half-a-loaf.mp4")
        self.assertEqual((code, err, film["cut"], film["changes"][0]["status"]), (0, "", 3, "delivered"))
        self.assertIn("Your change is being made.", out)
        price = film["changes"][0]["new_footage"]["price_usd"]
        self.assertIn(f"Saved half-a-loaf-2.mp4, 0.1 MB. Charged ${27 + price:.2f}, its changes included.", out)
        self.assertEqual((self.folder / "half-a-loaf.mp4").read_bytes(), first)
        self.assertEqual((self.folder / "half-a-loaf-2.mp4").read_bytes(), stand_in.mp4(film))
        self.assertIn("Here already: half-a-loaf-2.mp4", self.run_it("--resume", film["id"], "--out", "half-a-loaf.mp4")[1])

        self.studio.change(film, {"notes": ["Shot 1 again, closer.", "The music louder."], "max_price_usd": 0})  # and a no, said meanwhile
        self.assertIn("Turned down. Nothing was charged.", self.run_it("--resume", film["id"], "--cancel")[1])
        self.assertIn(f"Saved half-a-loaf-3.mp4, 0.1 MB. Charged ${27 + price:.2f}, its changes included.", self.run_it("--resume", film["id"], "--out", "half-a-loaf.mp4")[1])
        self.assertEqual((film["cut"], film["changes"][1]["status"], len(os.listdir(self.folder))), (4, "cancelled", 3))

    def test_what_is_not_in_the_cut_is_said_in_the_studios_words(self):
        self.run_it(LOAF, *ASKED, typed="yes\n")
        film = self.films()[0]
        change = {"id": "chg_1", "notes": [], "status": "delivered", "new_footage": None, "charged_usd": 0, "not_sent": [{"note": "A film about boats.", "message": "This asks for another film."}]}
        film["changes"] = [change]
        film["lines"] = {"checked": True, "not_as_written": [{"act": 2, "shot": 4, "written": "One left.", "heard": "One loaf."}, {"shot": None, "written": "Yes?", "heard": ""}], "put_back": [{"shot": 3, "written": "Go."}]}
        resumed = ("--resume", film["id"], "--out", "half-a-loaf.mp4")
        out = self.run_it(*resumed)[1]
        for words in (
            'Not made, from your last change: "A film about boats." (This asks for another film.)', 'Act 2, shot 4 is written "One left." and heard "One loaf.".',
            'One line is written "Yes?" and heard without it.', 'Shot 3 has its earlier take again, so what your change asked of "Go." is not done.',
        ):
            self.assertIn(words, out)
        self.assertNotIn("none is heard otherwise", out)
        film["lines"] = {"checked": False, "not_as_written": [], "put_back": []}
        change.update(status="failed", not_sent=[])
        self.assertRegex(self.run_it(*resumed)[1], r"Your last change was not made, and nothing was charged for it\.\nNot every spoken line could be checked against the script\.")
        change.update(status="queued", queued={"reason": "new_cut", "message": "A new cut of this film is being made, at no charge."})
        self.assertIn("A new cut of this film is being made, at no charge.", self.run_it(*resumed)[1])
        film["new_cut"] = {"since": "2026-12-26T00:00:00.000Z"}
        self.assertIn("The studio is making a new cut of this film, at no charge.", self.run_it(*resumed)[1])
        change.update(status="refused", queued=None, error={"code": "x", "message": "A file of it has expired."})
        self.assertIn("A file of it has expired.", self.run_it(*resumed)[1])

    def test_past_15_minutes_a_film_is_made_in_acts_and_paid_once(self):
        code, out, err = self.run_it(LOAF, "--seconds", "1200", "--resolution", "720p", typed="yes\n")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Past 15 minutes a film is made in acts. Your yes pays for all of it.", out)
        self.assertIn("6 of 7 acts made. Making act 7.", out)
        self.assertIn("Every act is made. Joining them into one film: nothing more is charged.", out)
        self.assertEqual(self.sent("/approve"), [{"script_version": 1}, {}])
        self.assertEqual((self.films()[0]["charged_usd"], self.studio.balance), (360.0, 640.0))
        self.assertTrue((self.folder / "half-a-loaf.mp4").exists())

    def test_the_next_episode_goes_on_from_the_film_before(self):
        self.run_it(LOAF, *ASKED, typed="yes\n")
        first = self.films()[0]["id"]
        code, out, _ = self.run_it(SHIFT, *ASKED, "--continues", first, typed="yes\n")
        self.assertEqual((code, self.films()[1]["continues"]), (0, first))
        self.assertIn(f"It goes on from {first}.", out)
        code, _, err = self.run_it(SHIFT, *ASKED, "--continues", "film_0")
        self.assertEqual((code, len(self.films())), (1, 2))
        self.assertIn("no film with this id exists on this account", err)

    def test_every_kind_of_file_arrives_whole(self):
        for name, raw, reads in (("a.fdx", FDX.encode(), FDX_READS), ("b.docx", docx(), WORD_READS), ("c.md", b"# One\n\nA street.", "# One\n\nA street."), ("d.txt", "Une rue, été.".encode(), "Une rue, été.")):
            with self.subTest(name):
                code, _, err = self.run_it(self.write(name, raw), *ASKED, typed="yes\n")
                self.assertEqual((code, err, self.films()[-1]["brief"]), (0, "", reads))
                self.assertTrue((self.folder / name).with_suffix(".mp4").exists())

    def test_a_hostile_file_sends_nothing(self):
        doctype = '<!DOCTYPE x [<!ENTITY c SYSTEM "file:///etc/passwd">]>'
        self.write("a.fdx", FDX.replace("<FinalDraft", doctype + "<FinalDraft").replace("One left.", "&c;"))
        self.write("a.docx", docx(WORD.replace("<w:document", doctype + "<w:document").replace("She waits.", "&c;")))
        for name in ("a.fdx", "a.docx"):
            code, out, err = self.run_it(name, *ASKED, typed="yes\n")
            self.assertEqual((code, out), (1, ""))
            self.assertIn(f"{name} declares a document type (DOCTYPE)", err)
        self.assertEqual(self.studio.calls, [])

    # ---- the length, the size, the pictures

    def test_the_length_and_the_size_are_asked_never_guessed(self):
        code, out, err = self.run_it(LOAF)
        self.assertEqual((code, self.films()), (1, []))
        self.assertIn("A screenplay page usually reads as about a minute, so this text as about 0:50.", out)
        self.assertRegex(out, r"720p +\$15\.00 .*\n +1080p +\$22\.50 ")
        self.assertIn("Nothing was ordered. Say the length with --seconds and the size with --resolution.", err)

        self.run_it(LOAF, "--quote", typed="five\n9\n\n1080\n")
        self.assertEqual((self.films()[0]["seconds"], self.films()[0]["resolution"]), (50, "1080p"))
        _, out, _ = self.run_it(LOAF, "--quote", typed="90\n720p\n")
        self.assertRegex(out, r"A film of 90 seconds, 16:9:\n +720p +\$27\.00 .*\n +1080p +\$40\.50 ")
        self.assertEqual((self.films()[1]["seconds"], self.films()[1]["resolution"]), (90, "720p"))

    def test_the_suggested_length_follows_the_text(self):
        for characters, reads, takes in ((30, "0:05", 15), (3000, "2:30", 150), (60_000, "50:00", 2400)):
            with self.subTest(characters):
                _, out, _ = self.run_it(self.write("a.txt", "a" * characters))
                self.assertNotIn("about 0.0", out)
                self.assertIn(f"as about {reads}." + " One film runs up to 40 minutes." * (takes == 2400), out)
                self.assertIn(f"Enter takes {takes}:", out)
        self.assertAlmostEqual(tool.pages_in("面" * 400), 1)

    def test_a_frame_made_at_one_size_asks_for_none(self):
        code, out, _ = self.run_it(LOAF, "--seconds", "60", "--aspect", "21:9", "--quote")
        self.assertEqual((code, self.films()[0]["resolution"]), (0, "1080p"))
        self.assertNotIn("720p", out)
        self.assertIn("21:9 is made at 1080p only.", self.run_it(LOAF, "--seconds", "60", "--aspect", "21:9", "--resolution", "720p")[2])

    def test_a_price_page_that_cannot_be_read_stops_nothing(self):
        page = self.studio.price_page()
        for other in ("<p>Under construction</p>", page.replace("9.00", "soon").replace("13.50", "NaN"), page.replace('"9.00"', "null"), page.replace("{", "[")):
            with self.subTest(other[:60]), mock.patch.object(self.studio, "price_page", return_value=other):
                code, out, _ = self.run_it(LOAF, *ASKED, "--quote")
                self.assertEqual(code, 0)
                self.assertIn("its price is at", out)
                self.assertIn("The price of this film: $27.00.", out)

    def test_pictures_go_along_and_keep_their_names_to_themselves(self):
        self.write("ruth-at-home.jpg", b"\xff\xd8\xffpicture")
        code, _, err = self.run_it(LOAF, *ASKED, "--quote", "--character", "Ruth=ruth-at-home.jpg", "--picture", "https://example.com/shop.png?a=b")
        self.assertEqual((code, err), (0, ""))
        name, data = next(iter(self.studio.files.items()))
        self.assertEqual((self.sent("/films")[0]["references"], data), ([{"url": name, "person": "Ruth"}, {"url": "https://example.com/shop.png?a=b"}], b"\xff\xd8\xffpicture"))
        self.assertFalse(any(b"ruth-at-home" in raw for _, _, _, raw in self.studio.calls))
        self.write("notes.txt", "not a picture")
        for picture, words in (("notes.txt", "notes.txt is not a picture"), ("none.jpg", "No such file")):
            self.assertIn(words, self.run_it(SHIFT, *ASKED, "--picture", picture)[2])
        self.assertEqual(len(self.films()), 1)

    # ---- when something goes wrong

    def test_an_answer_lost_on_the_way_is_one_film_paid_once(self):
        for lost in ("order", "look", "approve", "download", "content"):
            with self.subTest(lost):
                self.studio.lose = [lost]
                before, balance = len(self.films()), self.studio.balance
                script = self.write(f"{lost}.txt", f"INT. ROOM - DAY\n\nThe {lost}.")
                code, out, err = self.run_it(script, *ASKED, typed="yes\n")
                self.assertEqual((code, err, self.studio.lose), (0, "", []))
                self.assertEqual((len(self.films()) - before, balance - self.studio.balance), (1, 27.0))
                self.assertEqual((self.folder / f"{lost}.mp4").read_bytes(), stand_in.mp4(self.films()[-1]))
        self.studio.lose = ["cancel"]
        code, out, _ = self.run_it(LOAF, *ASKED, typed="no\n")
        self.assertEqual((code, self.films()[-1]["status"]), (0, "cancelled"))
        self.assertIn("Turned down. Nothing was charged.", out)

    def test_a_fault_of_the_line_is_tried_again_and_a_false_certificate_is_not(self):
        real, faults = tool.requests.request, []

        def request(method, address, **how):
            answer = real(method, address, **how)
            if faults and address.endswith("/approve"):  # the call went out, was done, and its answer is lost
                raise tool.requests.exceptions.SSLError(faults.pop())
            return answer

        with mock.patch.object(tool.requests, "request", request):
            faults.append("[SSL: DECRYPTION_FAILED_OR_BAD_RECORD_MAC] decryption failed or bad record mac (_ssl.c:2570)")
            code, _, err = self.run_it(LOAF, *ASKED, typed="yes\n")
            self.assertEqual((code, err, faults, self.films()[0]["status"], self.studio.balance), (0, "", [], "delivered", 973.0))
            faults.append("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate (_ssl.c:1000)")
            code, _, err = self.run_it(SHIFT, *ASKED, typed="yes\n")
            self.assertEqual((code, len(self.sent("/approve"))), (1, 3))
            self.assertIn(f"The certificate of {self.address}/v1 could not be checked, so nothing is sent to it.\nPick it up again: ", err)

    def test_a_download_that_never_arrives_whole_leaves_no_film_behind(self):
        self.studio.lose = ["download"] * tool.TRIES
        code, _, err = self.run_it(LOAF, *ASKED, typed="yes\n")
        film = self.films()[0]["id"]
        self.assertEqual((code, os.listdir(self.folder)), (1, []))
        self.assertIn(f"The film is safe at the studio.\nPick it up again: python3 script_to_film.py --resume {film} --out half-a-loaf.mp4", err)
        with mock.patch.object(stand_in, "MP4", stand_in.MP4[:-1]):  # a whole answer, and one byte short of the film
            self.assertEqual((self.run_it("--resume", film)[0], os.listdir(self.folder)), (1, []))
        self.assertEqual(self.run_it("--resume", film, "--out", "half-a-loaf.mp4")[0], 0)
        self.assertEqual((self.folder / "half-a-loaf.mp4").read_bytes(), stand_in.mp4(self.films()[0]))

    def test_the_same_command_twice_is_one_film(self):
        self.run_it(LOAF, *ASKED, "--quote")
        code, out, _ = self.run_it(LOAF, *ASKED, typed="yes\n")
        self.assertEqual((code, len(self.films())), (0, 1))
        self.assertIn("The studio has this script already.", out)
        code, out, _ = self.run_it(LOAF, *ASKED)  # made, and saved: nothing is asked, ordered or written again
        self.assertEqual((code, len(self.films()), os.listdir(self.folder)), (0, 1, ["half-a-loaf.mp4"]))
        self.assertIn("(a new one: --again)", out)
        self.run_it(LOAF, *ASKED, "--again", typed="yes\n")
        self.assertEqual(len(self.films()), 2)
        for other in (("--seconds", "61"), ("--aspect", "1:1"), ("--resolution", "720p"), ("--continues", self.films()[0]["id"])):
            self.run_it(LOAF, *ASKED, *other, "--quote")
        self.assertEqual(len(self.films()), 6)

    def test_a_file_already_there_is_never_written_over(self):
        mine = {"half-a-loaf.mp4": b"another film", "half-a-loaf.mp4.part": b"half of one", "half-a-loaf-2.mp4.part": b"half of another"}
        for name, data in mine.items():
            self.write(name, data)
        self.assertIn("Saved half-a-loaf-2.mp4", self.run_it(LOAF, *ASKED, typed="yes\n")[1])
        self.assertEqual({name: (self.folder / name).read_bytes() for name in mine}, mine)
        self.assertEqual(sorted(os.listdir(self.folder)), sorted([*mine, "half-a-loaf-2.mp4"]))

    def test_two_films_saved_at_once_under_one_name_are_two_files(self):
        for script in (LOAF, SHIFT):
            self.run_it(script, *ASKED, typed="yes\n")
        (one, two), real, meanwhile = self.films(), tool.requests.get, []

        def get(*asked, **how):
            with mock.patch.object(tool.requests, "get", real):  # the other film arrives while this one is on its way
                meanwhile.append(tool.save(two, pathlib.Path("film.mp4")))
            return real(*asked, **how)

        with mock.patch.object(tool.requests, "get", get):
            saved = tool.save(one, pathlib.Path("film.mp4"))
        self.assertEqual((meanwhile, saved), ([(pathlib.Path("film.mp4"), True)], (pathlib.Path("film-2.mp4"), True)))
        self.assertEqual([pathlib.Path(name).read_bytes() for name in ("film.mp4", "film-2.mp4")], [stand_in.mp4(two), stand_in.mp4(one)])
        self.assertEqual(len(os.listdir(self.folder)), 4)

    def test_a_film_that_fails_costs_nothing_and_the_next_run_is_a_new_one(self):
        for fail, words in (("script", "The studio could not write a script for this brief. Nothing was charged."), ("film", "The studio could not finish this film. Nothing was charged.")):
            with self.subTest(fail):
                self.studio.fail, script = fail, self.write(f"{fail}.txt", f"INT. ROOM - DAY\n\nThe {fail}.")
                code, _, err = self.run_it(script, *ASKED, typed="yes\n")
                self.assertEqual((code, err.strip()), (1, words))
                failed, self.studio.fail = self.films()[-1]["id"], None
                self.assertEqual(self.run_it("--resume", failed)[2].strip(), words)
                self.assertEqual(self.run_it(script, *ASKED, typed="yes\n")[0], 0)
                self.assertNotEqual(self.films()[-1]["id"], failed)

    def test_a_balance_too_small_says_what_to_do_and_keeps_the_script(self):
        self.studio.balance = 5
        code, _, err = self.run_it(LOAF, *ASKED, typed="yes\n")
        self.assertEqual((code, self.films()[0]["status"]), (1, "awaiting_approval"))
        self.assertIn("This film is $27.00 and this account has $5.00. Nothing was held.", err)
        self.assertIn("Add funds: https://loopling.ai/developers/billing", err)
        with self.assertRaises(stand_in.No) as refused:  # a film that would start by itself is weighed at the order
            self.studio.create({"brief": "A street.", "seconds": 60}, None)
        self.assertEqual((refused.exception.status, refused.exception.body["error"]["usual_usd"], len(self.films())), (402, 27.0, 1))
        self.studio.balance = 50
        self.assertEqual(self.run_it("--resume", self.films()[0]["id"], "--approve", "1")[0], 0)
        self.assertEqual((self.studio.balance, self.run_it(SHIFT, *ASKED, typed="no\n")[0], self.studio.balance), (23, 0, 23))  # a no holds nothing and gives nothing back

    def test_a_refusal_is_shown_in_the_words_of_the_api(self):
        limit = "This account has had its 5 unapproved scripts of the past 24 hours. The next place frees at 2026-12-27T09:00:00Z."
        self.studio.refuse = [stand_in.No(429, "rate_limit_error", "script_limit", limit, {"Retry-After": "40000"})]
        code, _, err = self.run_it(LOAF, *ASKED)
        self.assertEqual((code, err.strip(), self.films()), (1, limit, []))
        self.studio.refuse = [stand_in.No(503, "provider_error", "provider_unavailable", "Busy.", {"Retry-After": "5"})]  # and a short wait is waited
        self.assertEqual(self.run_it(LOAF, *ASKED, "--quote")[0], 0)
        tool.time.sleep.assert_any_call(5.0)
        self.studio.refuse = [stand_in.conflict("idempotency_conflict", "This Idempotency-Key already belongs to a different request.")]  # that same order, still being written down
        self.assertEqual((self.run_it(SHIFT, *ASKED, "--quote")[0], len(self.films())), (0, 2))
        self.assertIn("No film with this id exists on this account.", self.run_it("--resume", "film_0")[2])

    def test_a_no_never_pays_for_seconds_already_filmed(self):
        self.run_it(LOAF, *ASKED, "--quote")
        film = self.films()[0]
        self.studio.approve(film, {"script_version": 1}, None)
        self.studio.make(film)
        code, _, err = self.run_it("--resume", film["id"], "--cancel")
        self.assertEqual((code, film["status"]), (1, "making"))
        self.assertIn("more than your max_charge_usd. Nothing was cancelled.\nTo stop the film and pay that: https://loopling.ai/developers/docs/films#sec-cancel", err)
        self.studio.cancel(film, {})  # by another program, which pays for what is filmed
        self.assertEqual((film["charged_usd"], self.studio.balance), (7.2, 992.8))  # two shots of 8 seconds
        self.assertEqual(self.run_it("--resume", film["id"], "--cancel"), (0, "This film was cancelled before, and $7.20 was charged for the seconds filmed.\n", ""))
        self.assertEqual(self.run_it("--resume", film["id"]), (1, "", "Cancelled by request. Charged $7.20.\n"))

    def test_a_no_that_comes_too_late_is_answered_in_the_words_of_the_api(self):
        self.run_it(LOAF, "--seconds", "1200", "--resolution", "720p", "--quote")
        film = self.films()[0]
        self.studio.approve(film, {"script_version": 1}, None)
        while film["status"] == "making":
            self.studio.make(film)
        code, _, err = self.run_it("--resume", film["id"], "--cancel")
        self.assertEqual((code, film["awaiting_approval"]["reason"]), (1, "acts_ready"))
        self.assertIn(f"it is being finished and delivered, and can no longer be cancelled.\nPick it up again: python3 script_to_film.py --resume {film['id']}\n", err)

    def test_a_paid_film_is_waited_for_through_a_long_outage(self):
        real, noes = self.studio.look, [stand_in.No(503, "provider_error", "provider_unavailable", "Temporarily unavailable. Retry later.", {"Retry-After": "300"})]

        def look(film):
            if film["status"] == "making" and noes:
                raise noes.pop()
            return real(film)

        with mock.patch.object(self.studio, "look", look):
            code, out, err = self.run_it(LOAF, *ASKED, typed="yes\n")
            self.assertEqual((code, err, self.films()[0]["status"]), (0, "", "delivered"))
            self.assertIn("No answer just now. The studio goes on, and this looks again.", out)
            noes.append(stand_in.No(401, "authentication_error", "invalid_api_key", "The API key is missing, unknown, revoked or expired."))
            code, _, err = self.run_it(SHIFT, *ASKED, typed="yes\n")
        self.assertEqual((code, self.films()[1]["status"]), (1, "making"))
        self.assertIn(f"Your keys: https://loopling.ai/developers/keys\nPick it up again: python3 script_to_film.py --resume {self.films()[1]['id']} --out the-early-shift.mp4", err)

    def test_a_long_silence_does_not_end_the_wait_and_ctrl_c_says_how_to_go_on(self):
        self.studio.lose = ["look"] * 30
        self.assertEqual(self.run_it(LOAF, *ASKED, typed="yes\n")[0], 0)
        self.studio.lose = ["look"] * 500
        code, _, err = self.run_it(SHIFT, *ASKED, typed="yes\n")
        self.assertEqual(code, 1)
        self.assertIn(f"Pick it up again: python3 script_to_film.py --resume {self.films()[1]['id']} --out the-early-shift.mp4", err)
        self.studio.lose = []
        with mock.patch.object(tool.time, "sleep", side_effect=KeyboardInterrupt):
            code, _, err = self.run_it("--resume", self.films()[1]["id"], "--approve", "1")
        self.assertEqual(code, 130)
        self.assertIn(f"The studio goes on without this window.\nPick it up again: python3 script_to_film.py --resume {self.films()[1]['id']}", err)

    # ---- the key

    def test_the_key_goes_to_the_api_and_nowhere_else(self):
        _, out, err = self.run_it(LOAF, *ASKED, typed="yes\n")
        seen = {("api" if path.startswith("/v1/") else path.split("/")[1].split("?")[0]): headers.get("Authorization") for _, path, headers, _ in self.studio.calls}
        self.assertEqual(seen, {"pricing": None, "api": f"Bearer {stand_in.KEY}", "signed": None})
        self.assertNotIn(stand_in.KEY, out + err)

    def test_a_key_that_is_missing_wrong_or_broken_is_never_shown(self):
        for key, words in (("", "Set LOOPLING_API_KEY first."), ("lpl_wrong", "The API key is missing, unknown, revoked or expired."), ("lpl_a\nb", "holds a character no key has"), ("lpl_é", "holds a character no key has")):
            with self.subTest(key), mock.patch.dict(os.environ, {"LOOPLING_API_KEY": key}):
                code, out, err = self.run_it(LOAF, *ASKED)
                self.assertEqual((code, self.films()), (1, []))
                self.assertIn(words, err)
                self.assertFalse(key and key in out + err)

    # ---- the command

    def test_the_text_can_be_seen_as_it_would_be_sent(self):
        self.write("a.docx", docx())
        with mock.patch.dict(os.environ, {"LOOPLING_API_KEY": ""}):
            self.assertEqual(self.run_it("a.docx", "--text"), (0, WORD_READS + "\n", ""))
        self.assertEqual(self.studio.calls, [])

    def test_a_command_that_makes_no_sense_is_refused(self):
        for words in ((), (LOAF, "--resume", "film_1"), ("--resume", "film_1", "--seconds", "60"), (LOAF, "--approve", "1"), (LOAF, "--cancel"), ("--resume", "film_1", "--cancel", "--approve", "1"),
                      ("--resume", "../me"), (LOAF, "--seconds", "14"), (LOAF, "--seconds", "2401"), (LOAF, "--seconds", "1e3"), (LOAF, "--aspect", "2:1"), (LOAF, "--resolution", "4k"), (LOAF, "--character", "ruth.jpg")):
            with self.subTest(words), self.assertRaises(SystemExit) as stopped:
                self.run_it(*words)
            self.assertEqual(stopped.exception.code, 2)
        for out, words in (("none/film.mp4", "There is no folder none\n"), (".", ". is a folder. Say the film's own name too, --out film.mp4 for one.\n")):
            self.assertEqual(self.run_it(LOAF, *ASKED, "--out", out), (1, "", words))
        self.assertEqual(self.studio.calls, [])

    def test_it_runs_as_a_program(self):
        env = {**os.environ, "LOOPLING_API_BASE": self.address + "/v1", "LOOPLING_POLL_SECONDS": "0"}
        done = subprocess.run([sys.executable, ROOT / "script_to_film.py", LOAF, *ASKED], input="yes\n", capture_output=True, text=True, env=env, cwd=self.folder)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual((self.folder / "half-a-loaf.mp4").read_bytes(), stand_in.mp4(self.films()[0]))
        with subprocess.Popen([sys.executable, ROOT / "script_to_film.py", SHIFT, *ASKED, "--quote"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=self.folder) as run:
            self.assertIn("the-early-shift.fountain", run.stdout.readline())
            run.stdout.close()  # as `| head -1` does
            self.assertEqual(run.stderr.read(), "")


class Prices(Case):
    PAGE = stand_in.Studio().price_page()

    def rewrite(self, page: str, *files, day="2026-12-26"):
        source, out = self.write("page.html", page), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return update_prices.main([*map(str, files), "--page", str(source), "--date", day]), out.getvalue()

    def test_every_figure_is_worked_out_from_the_two_rates(self):
        page = self.write("a.md", "A film is <!-- prices:start rates --><!-- prices:end -->.\n\n<!-- prices:start table seconds=15,60,600 -->\n<!-- prices:end -->\n\nAn episode: <!-- prices:start film seconds=90 -->?<!-- prices:end -->.\n")
        self.assertEqual(self.rewrite(self.PAGE, page)[0], 0)
        text = page.read_text()
        self.assertIn("A film is <!-- prices:start rates -->$0.30 a second at 720p, $0.45 at 1080p<!-- prices:end -->.", text)
        for row in ("| 15 seconds | $4.50 | $6.75 |", "| 60 seconds | $18 | $27 |", "| 10 minutes | $180 | $270 |", "read on December 26, 2026."):
            self.assertIn(row, text)
        self.assertIn("-->$27 at 720p or $40.50 at 1080p<!--", text)

        self.assertIn("no figure changed", self.rewrite(self.PAGE, page, day="2026-12-30")[1])
        self.assertEqual(page.read_text(), text)
        self.rewrite(self.PAGE, page, day="2027-01-01")  # the same figures in a new month: the day alone moves
        self.assertEqual(page.read_text(), text.replace("December 26, 2026", "January 1, 2027"))
        self.rewrite(self.PAGE.replace("9.00", "8.40"), page, day="2027-01-09")
        self.assertIn("| 60 seconds | $16.80 | $27 |", page.read_text())
        self.assertIn("read on January 9, 2027.", page.read_text())

    def test_an_answer_shown_as_json_keeps_its_words_and_gets_its_price(self):
        page = self.write("a.md", '<!-- prices:start json seconds=30 resolution=720p -->\n```json\n{ "status": "making", "price": { "usd": 1, "reason": "30 seconds at $9 a second." } }\n```\n<!-- prices:end -->\n')
        self.rewrite(self.PAGE, page)
        self.assertIn('{ "status": "making", "price": { "usd": 9, "reason": "30 seconds at $0.30 a second." } }', page.read_text())

    def test_a_page_without_both_prices_changes_nothing(self):
        text = "<!-- prices:start rates -->as it was<!-- prices:end -->"
        page = self.write("a.md", text)
        for source in ("<p>closed</p>", self.PAGE.replace("A film, 30 s at 720p", "A film"), self.PAGE.replace("9.00", "soon"), self.PAGE.replace("USD", "EUR")):
            code, out = self.rewrite(source, page)
            self.assertEqual((code, page.read_text()), (1, text))
            self.assertIn("Prices left as they were: ", out)
            self.assertIn("does not hold a price at both 720p and 1080p", out)
        bad = self.write("b.md", "<!-- prices:start nonsense --><!-- prices:end -->")
        self.assertEqual((self.rewrite(self.PAGE, page, bad)[0], page.read_text()), (1, text))  # one bad file, and none is written


class Skill(unittest.TestCase):
    FOLDER = ROOT / "skills" / "script-to-film"

    def test_the_skill_carries_the_tool_itself(self):  # an installer copies this folder, not the repository
        self.assertEqual((self.FOLDER / "script_to_film.py").read_bytes(), (ROOT / "script_to_film.py").read_bytes(), "run: cp script_to_film.py skills/script-to-film/")

    def test_an_agent_can_find_it(self):
        head = (self.FOLDER / "SKILL.md").read_text(encoding="utf-8").split("---\n")[1]
        fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
        self.assertEqual(fields["name"], self.FOLDER.name)
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertLessEqual(len(fields["compatibility"]), 500)


if __name__ == "__main__":
    unittest.main()
