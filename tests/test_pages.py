"""Everything the README, the docs page and the skill show, run as it stands there against the stand-in.

    python3 -m unittest discover tests
"""

import base64
import contextlib
import hashlib
import hmac
import io
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import script_to_film as tool  # noqa: E402
import stand_in  # noqa: E402

README, DOCS, SKILL = ROOT / "README.md", ROOT / "docs" / "script-to-film-api.md", ROOT / "skills" / "script-to-film" / "SKILL.md"
SCRIPT = (ROOT / "examples" / "half-a-loaf.fountain").read_text(encoding="utf-8")
FENCE = re.compile(r"^( *)```(\w+)\n(.*?)^\1```", re.S | re.M)


def blocks(page: pathlib.Path, kind: str) -> list[str]:
    return [textwrap.dedent(found[3]) for found in FENCE.finditer(page.read_text(encoding="utf-8")) if found[2] == kind]


def calls(page: pathlib.Path) -> list[str]:
    """Each call a page shows, as it is pasted."""
    return [each for block in blocks(page, "bash") for each in re.split(r"^(?=curl )", block, flags=re.M) if each.startswith("curl ")]


class Pages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        for name in ("my-script.fountain", "my-next-script.fountain"):
            (self.folder / name).write_text(SCRIPT, encoding="utf-8")
        (self.folder / "ruth.jpg").write_bytes(b"\xff\xd8\xffpicture")
        (self.folder / "examples").symlink_to(ROOT / "examples")
        here = stand_in.StandIn()
        self.addCleanup(here.close)
        self.studio, self.address = here.studio, here.address

    def until(self, film: dict, *statuses: str) -> dict:
        while film["status"] not in statuses:
            self.studio.look(film)
        return film

    def film(self, status: str) -> dict:
        """A film that stands there."""
        film = self.until(self.studio.create({"brief": SCRIPT, "seconds": 60, "max_price_usd": 0}, None)[0], "awaiting_approval")
        if status != "awaiting_approval":
            self.until(self.studio.approve(film, {"script_version": 1}, None)[0], status)
        return film

    def paste(self, typed: str, film: str = "", answers: str = "") -> subprocess.CompletedProcess:
        """What a page shows, typed into a shell: it reaches the stand-in in place of loopling, and nothing else in it is changed."""
        tools = f"curl() {{ command curl -sS -w '\\n%{{http_code}}' \"$@\"; }}\npython3() {{ {shlex.quote(sys.executable)} \"$@\"; }}\n"
        typed = typed.replace("https://loopling.ai/v1", self.address + "/v1").replace("film_…", film).replace("python3 script_to_film.py", f"python3 {shlex.quote(str(ROOT / 'script_to_film.py'))}")
        env = {**os.environ, "LOOPLING_API_KEY": stand_in.KEY, "LOOPLING_API_BASE": self.address + "/v1", "LOOPLING_POLL_SECONDS": "0", "FILM": film}
        return subprocess.run(["bash", "-c", tools + typed], input=answers, capture_output=True, text=True, env=env, cwd=self.folder)

    def call(self, typed: str, film: str = "") -> tuple[int, dict]:
        done = self.paste(typed, film)
        body, _, status = done.stdout.rpartition("\n")
        self.assertEqual(done.stderr, "")
        return int(status), json.loads(body) if body.strip() else {}

    def test_the_three_calls_of_the_first_screen_make_a_film(self):
        order, read, yes = calls(README)
        status, film = self.call(order)
        self.assertEqual((status, film["status"], film["seconds"], film["resolution"], film["max_price_usd"]), (202, "queued", 30, "1080p", 0))
        kept = self.until(self.studio.films[film["id"]], "awaiting_approval")
        status, film = self.call(read, film["id"])
        self.assertEqual((status, film["status"], film["price"]["usd"], film["charged_usd"]), (200, "awaiting_approval", 13.5, None))
        self.assertIn(("TOM", "I only have half."), [(shot.get("speaker"), shot.get("words")) for shot in film["script"]["shots"]])
        status, film = self.call(yes, film["id"])
        self.assertEqual((status, film["status"], self.studio.balance), (200, "making", 986.5))
        self.assertEqual(self.until(kept, "delivered")["charged_usd"], 13.5)

    def test_every_call_shown_is_taken(self):
        seen = set()
        for page in (DOCS, SKILL):
            for typed in calls(page):
                what = re.search(r"/v1/(films|files)(?:/[^/\s]+)?(/\w+)?", typed)
                needs = {"/content": ["delivered"], "/changes": ["awaiting_approval", "delivered"], "/approve": ["awaiting_approval"], "/cancel": ["awaiting_approval"]}.get(what[2], ["making"])
                for status in ["delivered"] if "-d '{}'" in typed else needs:
                    with self.subTest(page=page.name, call=typed.splitlines()[0], film=status):
                        film = self.film(status)
                        if "-d '{}'" in typed:  # a yes with no version: to the price of a change
                            price = self.studio.change(film, {"notes": "Shot 1 again.", "max_price_usd": 0})["changes"][0]["new_footage"]["price_usd"]
                        answered, said = self.call(typed, film["id"])
                        self.assertIn(answered, (200, 201, 202), said)
                        seen.add(what[2] or what[1])
                        if "continues" in typed:
                            self.assertEqual(said["continues"], film["id"])
                        if "<my-" in typed:
                            self.assertEqual((said["brief"], said["seconds"], said["aspect_ratio"], said["resolution"], said["max_price_usd"]), (SCRIPT.strip(), 60, "9:16", "1080p", 0))
                        if what[2] == "/changes":
                            self.assertEqual(len(film["changes"]), 1)
                        if what[2] == "/cancel":
                            self.assertEqual((film["status"], film["charged_usd"]), ("cancelled", 0))
                        if "-d '{}'" in typed:
                            self.assertEqual(self.until(film, "delivered")["charged_usd"], 27 + price)
                        if what[2] == "/content":
                            self.assertEqual((self.folder / "film.mp4").read_bytes(), stand_in.mp4(film))
        self.assertEqual(seen, {"films", "files", "/approve", "/cancel", "/content", "/changes"})

    def test_a_change_of_a_finished_film_waits_at_its_price_as_the_docs_say(self):
        typed = next(each for each in calls(DOCS) if "again" in each)
        for answer in ("approve", "cancel"):
            with self.subTest(answer):
                film = self.film("delivered")
                self.call(typed, film["id"])
                change = film["changes"][0]
                self.assertEqual((len(change["free_notes"]), len(change["new_footage"]["notes"])), (1, 1))
                self.assertGreater(change["new_footage"]["price_usd"], 0)
                self.until(film, "delivered")
                self.assertEqual((film["awaiting_approval"]["change_id"], film["charged_usd"]), (change["id"], 27))
                if answer == "approve":
                    self.studio.approve(film, {}, None)
                    self.assertEqual(self.until(film, "delivered")["charged_usd"], 27 + change["new_footage"]["price_usd"])
                else:
                    self.studio.cancel(film, {"max_charge_usd": 0})
                    self.assertEqual((film["status"], film["charged_usd"], change["status"]), ("delivered", 27, "cancelled"))

    def test_every_command_shown_runs(self):
        for page in (README, SKILL):
            for typed in [line for block in blocks(page, "bash") for line in block.splitlines() if line.startswith("python3 script_to_film.py")]:
                with self.subTest(page=page.name, command=typed):
                    self.studio.keys.clear()  # (the same order twice is one film, and here each is the first)
                    film = self.film("awaiting_approval" if "--resume" in typed else "making")
                    done = self.paste(typed, film["id"], "1080p\nyes\n")
                    if "/dev/null" in typed:  # the prices alone
                        self.assertRegex(done.stdout, r"720p +\$[\d.]+ .*\n +1080p +\$[\d.]+ ")
                        self.assertIn("Nothing was ordered.", done.stderr)
                        continue
                    self.assertEqual((done.returncode, done.stderr), (0, ""))
                    self.assertIn("Nothing is made and nothing is charged." if "--quote" in typed else "\nSaved ", done.stdout)

    def test_every_flag_shown_is_one_the_tool_has(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            tool.main(["--help"])
        flags = set(re.findall(r"--[a-z]+", out.getvalue()))
        for page in (README, DOCS, SKILL):
            self.assertEqual(set(re.findall(r"(?<![\w-])--[a-z]+", page.read_text(encoding="utf-8"))) - flags, set(), page.name)

    def test_an_answer_shown_adds_up(self):
        film = json.loads(blocks(README, "json")[0])
        seconds, rate = map(float, re.fullmatch(r"(\d+) seconds at \$([\d.]+) a second\.", film["price"]["reason"]).groups())
        self.assertEqual((seconds, round(seconds * rate, 2)), (sum(shot["seconds"] for shot in film["script"]["shots"]), film["price"]["usd"]))

    def test_the_signature_check_takes_what_is_signed_and_nothing_else(self):
        space = {}
        exec(compile(blocks(DOCS, "python")[0], str(DOCS), "exec"), space)
        secret, other = ("whsec_" + base64.b64encode(each * 24).decode() for each in (b"a", b"b"))

        def headers(body: bytes, *secrets: str, at: float) -> dict:
            signed = [base64.b64encode(hmac.new(base64.b64decode(each[6:]), b"msg_1.%d." % at + body, hashlib.sha256).digest()).decode() for each in secrets]
            return {"webhook-id": "msg_1", "webhook-timestamp": str(int(at)), "webhook-signature": " ".join(f"v1,{each}" for each in signed)}

        now, body = time.time(), '{"type":"film.delivered","data":{"title":"Été"}}'.encode()
        for name, sent, words, takes in (
            ("signed", body, headers(body, secret, at=now), True),
            ("signed by the old secret and the new", body, headers(body, other, secret, at=now), True),
            ("changed on the way", body + b" ", headers(body, secret, at=now), False),
            ("another secret", body, headers(body, other, at=now), False),
            ("an old one sent again", body, headers(body, secret, at=now - 301), False),
            ("not a signature", body, {**headers(body, at=now), "webhook-signature": "v1,é v2,a"}, False),
        ):
            with self.subTest(name):
                self.assertIs(space["verify_webhook"](sent, words, secret), takes)


if __name__ == "__main__":
    unittest.main()
