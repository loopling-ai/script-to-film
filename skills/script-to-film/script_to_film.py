#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["requests"]
# ///
"""Script to film: a script file in, a finished film out, through loopling's Studio API.

    python3 script_to_film.py my-script.fountain --seconds 90 --aspect 9:16

Your text goes to the studio whole, as you wrote it. The studio writes its shooting script from it, and nothing is
charged. You read that script here with the film's exact price, and type yes or no. After a yes the film is made, and
saved as one MP4: every shot, the voices, the music and the edit.

It reads .fountain, .txt, .md, .fdx (Final Draft) and .docx (Word). It needs Python 3.9 or newer, the requests package,
and an API key in LOOPLING_API_KEY: https://loopling.ai/developers/keys
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import io
import itertools
import json
import mimetypes
import os
import pathlib
import re
import shlex
import subprocess
import sys
import time
import unicodedata
import zipfile
import zlib
from decimal import Decimal
from xml.parsers import expat

try:
    import requests
except ImportError:  # main() says it in words; scripts/update_prices.py reads the price page without it
    requests = None

API = os.environ.get("LOOPLING_API_BASE", "https://loopling.ai/v1").rstrip("/")
PRICE_PAGE = re.sub(r"/v1$", "", API) + "/pricing"
DOCS = "https://loopling.ai/developers/docs/films"
KEYS = "https://loopling.ai/developers/keys"
BILLING = "https://loopling.ai/developers/billing"
AGENT = "script-to-film/1.0 (+https://github.com/loopling-ai/script-to-film)"

READS = (".fountain", ".txt", ".md", ".fdx", ".docx")
MOST_BYTES = 20 * 1024 * 1024  # of a file, and of anything unpacked from one
MOST_CHARACTERS = 64_000  # of one film's script, as the API counts them
SHORTEST, LONGEST = 15, 2400  # seconds one film may run
IN_ACTS = 900  # a film longer than this is made in acts
FRAMES = ("16:9", "9:16", "21:9", "4:3", "3:4", "1:1")
SIZES = ("720p", "1080p")
TRIES = 5  # of one call, or one download, that breaks off
PACE = os.environ.get("LOOPLING_POLL_SECONDS")  # between two looks at a film: only the stand-in in tests/ needs another


class Stop(Exception):
    """Something the person has to do or know. Its words are shown as they are."""


class CutOff(Stop):
    """The line broke or a file could not be written. The film goes on, and can be picked up again."""


class Refused(Stop):
    """The API said no: `code` is its stable reason, the words are its own."""

    def __init__(self, status: int, error: dict):
        super().__init__(error.get("message") or f"loopling answered {status}.")
        self.status, self.code = status, error.get("code", "")


# --------------------------------------------------------------------------------------------- reading the script


class Unreadable(Exception):
    """Why a file cannot be read, in words that follow its name."""


def read_script(path: pathlib.Path) -> str:
    """The text of the file, whole and as it is written."""
    if path.suffix.lower() not in READS:
        raise Stop(f"{path.name}: this tool reads {', '.join(READS[:-1])} and {READS[-1]}. Save or export your script as one of them.")
    try:
        if not path.is_file():
            raise Stop(f"There is no file {path}")
        if path.stat().st_size > MOST_BYTES:
            raise Unreadable(f"is larger than {MOST_BYTES >> 20} MB, which no script is.")
        text = {".fdx": fdx_text, ".docx": docx_text}.get(path.suffix.lower(), plain_text)(path.read_bytes())
    except Unreadable as why:
        raise Stop(f"{path.name} {why}")
    except OSError as err:
        raise Stop(f"{path}: {err.strerror or err}")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise Stop(f"{path.name} has no text in it.")
    if characters(text) > MOST_CHARACTERS:
        raise Stop(
            f"{path.name} has {characters(text):,} characters, and one film takes {MOST_CHARACTERS:,}. Nothing is cut here: "
            "make it two files or more, a film each. --continues goes on from the film before, with the same characters."
        )
    return text


def characters(text: str) -> int:
    """As the API counts them: UTF-16 code units, so most emoji count two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def plain_text(raw: bytes) -> str:
    """UTF-8, or UTF-16 where the file says so. Any other encoding would be a guess, and a guess changes letters."""
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        raise Unreadable("is not UTF-8 text. Open it, save it as UTF-8, and run this again.")
    if "\0" in text:
        raise Unreadable("is not a text file.")
    return text


def longer(paragraph: str, more: str) -> str:
    """A paragraph and what follows in it. One that outgrows a whole film's script is in no script, and ends the reading:
    a small file can hold millions of pieces of one, and would keep this busy for minutes."""
    if len(paragraph) > MOST_CHARACTERS:
        raise Unreadable(f"has one paragraph of more than {MOST_CHARACTERS:,} characters, and a whole film takes {MOST_CHARACTERS:,}.")
    return paragraph + more


def read_xml(raw: bytes, start=None, words=None, end=None) -> None:
    """XML read piece by piece, each handler given the path of elements it is in.

    A document type is refused before anything in it is read, and with it every entity a file could define: nothing is
    fetched from outside the file, and nothing in it can grow.
    """
    path: list[str] = []

    def refuse(*_):
        raise Unreadable("declares a document type (DOCTYPE), which no script needs, so it is not read.")

    def opened(name, attributes):
        path.append(name.rpartition(" ")[2])
        if len(path) > 200:
            raise Unreadable("is nested deeper than any script, so it is not read.")
        if start:
            start(path, name, attributes)

    def closed(_):
        if end:
            end(path)
        path.pop()

    def said(text):
        if words:
            words(path, text)

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = refuse
    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = opened, closed, said
    try:
        parser.Parse(raw, True)
    except (expat.ExpatError, LookupError, ValueError) as err:
        raise Unreadable(f"is damaged: {err}.")


def fdx_text(raw: bytes) -> str:
    """A Final Draft script as it reads on its pages: the title page, then the body, a speech under its cue.

    Script notes, headers, footers and omitted scenes are not on those pages, so they stay out. Two people speaking at
    once read one after the other.
    """
    title: list[list[str]] = []  # blocks, each [its type, its text]
    body: list[list[str]] = []
    capitals, setting = set(), ""

    def page_of(path):
        """The page a block belongs to, when `path` is a block of the script itself; else None."""
        if path[-1:] == ["Paragraph"] and path[-2:-1] in (["Content"], ["DualDialogue"]):
            return body if path[:2] == ["FinalDraft", "Content"] else title if path[:3] == ["FinalDraft", "TitlePage", "Content"] else None

    def start(path, _, attributes):
        nonlocal setting
        page = page_of(path)
        if page is not None:
            page.append([attributes.get("Type", ""), ""])
        elif path[-1] == "ElementSettings":
            setting = attributes.get("Type", "")
        elif path[-2:] == ["ElementSettings", "FontSpec"] and "AllCaps" in attributes.get("Style", ""):
            capitals.add(setting)  # a type of block the script shows in capitals, however it was typed

    def words(path, text):
        page = page_of(path[:-1]) if path[-1] == "Text" else None
        if page is not None:
            page[-1][1] = longer(page[-1][1], text)

    read_xml(raw, start, words)
    lines, before = [text.strip() for _, text in title if text.strip()], ""
    for kind, text in body:
        if text.strip():
            speech = before in ("Character", "Parenthetical") or (before == "Dialogue" and kind in ("Dialogue", "Parenthetical"))
            lines += [] if speech else [""]
            lines.append((text.upper() if kind in capitals else text).strip())
            before = kind
    return "\n".join(lines)


def docx_text(raw: bytes) -> str:
    """A Word document as it reads: its paragraphs, tables (a row to a line) and text boxes.

    Text deleted under Track Changes stays out. So do comments, footnotes, headers and the numbers Word draws beside a
    list, which are not in the document's text.
    """
    try:
        box = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, NotImplementedError, ValueError):
        raise Unreadable("is not a Word .docx file, or it is locked with a password. Save it as .docx again, without one.")

    def part(name: str) -> bytes:
        try:
            if box.getinfo(name).compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise zipfile.BadZipFile("a .docx is packed in one of these two ways")
            with box.open(name) as file:
                data = file.read(MOST_BYTES + 1)
        except KeyError:
            raise Unreadable("has no Word document in it.")
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError, ValueError):
            raise Unreadable("is damaged, or locked with a password. Save it as .docx again.")
        if len(data) > MOST_BYTES:
            raise Unreadable(f"unpacks to more than {MOST_BYTES >> 20} MB of text, which no script does.")
        return data

    main = []

    def relation(path, _, attributes):
        if path[-1] == "Relationship" and attributes.get("Type", "").endswith("/officeDocument"):
            main.append(attributes.get("Target", "").lstrip("/"))

    read_xml(part("_rels/.rels"), relation)

    lines: list[str] = []  # of the document
    paragraphs: list[str] = []  # open ones: a text box is a paragraph inside a paragraph
    rows: list[list[str]] = []  # open table rows, each with its finished cells
    cells: list[list[str]] = []  # open cells, each with its finished lines
    ours: list[bool] = []  # whether each open element is Word's own: a drawing or a formula has a `t` too
    word = ("http://schemas.openxmlformats.org/wordprocessingml/2006/main ", "http://purl.oclc.org/ooxml/wordprocessingml/main ")
    left_out = {"del", "moveFrom", "pPr", "Fallback"}  # text taken out or moved away, a paragraph's tab stops, a box drawn twice
    marks = {"tab": "\t", "ptab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}

    def start(path, name, _):
        ours.append(name.startswith(word) and not left_out.intersection(path))
        if not ours[-1]:
            return
        if path[-1] == "p":
            paragraphs.append("")
        elif path[-1] == "tr":
            rows.append([])
        elif path[-1] == "tc":
            cells.append([])
        elif path[-1] in marks and paragraphs:
            paragraphs[-1] = longer(paragraphs[-1], marks[path[-1]])

    def words(path, text):
        if ours[-1] and path[-1] == "t" and paragraphs:
            paragraphs[-1] = longer(paragraphs[-1], text)

    def end(path):
        if not ours.pop():
            return
        if path[-1] == "p":
            (cells[-1] if cells else lines).append(paragraphs.pop())
        elif path[-1] == "tc" and rows:
            rows[-1].append(" ".join(line for line in cells.pop() if line.strip()))
        elif path[-1] == "tr":
            (cells[-1] if cells else lines).append(" | ".join(rows.pop()))

    read_xml(part(main[0] if main else "word/document.xml"), start, words, end)
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------- length and price


def pages_in(text: str) -> float:
    """About how many screenplay pages the text fills: 1,200 characters to a page, a Chinese, Japanese or Korean
    character counting three."""
    return sum(3 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text) / 1200


def usd(amount) -> str:
    dollars, _, cents = f"{Decimal(str(amount)):,.4f}".partition(".")
    return f"${dollars}.{cents.rstrip('0').ljust(2, '0')}"


def rates_in(page: str) -> dict[str, Decimal]:
    """Dollars a second of finished film at each size, from the offers the price page publishes as data (schema.org),
    "A film, 30 s at 720p" for one. A size whose offers disagree is left out."""
    found: dict[str, set[Decimal]] = {}
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            left = [json.loads(block)]
        except ValueError:
            continue
        while left:
            each = left.pop()
            if isinstance(each, list):
                left += each
            elif isinstance(each, dict):
                left += each.values()
                offer = re.fullmatch(r"A film, ([1-9]\d*) s at (\d+p)", str(each.get("name")))
                price = re.fullmatch(r"\d+(\.\d+)?", str(each.get("price")))
                if offer and price and each.get("priceCurrency") == "USD":
                    found.setdefault(offer[2], set()).add(Decimal(price[0]) / int(offer[1]))
    return {size: rate for size, (rate, *others) in found.items() if not others and rate > 0}


def live_rates() -> dict[str, Decimal]:
    """The rates as they stand now, or nothing: the exact price comes with the script either way."""
    try:
        answer = requests.get(PRICE_PAGE, headers={"User-Agent": AGENT}, timeout=20)
        return rates_in(answer.text) if answer.ok else {}
    except requests.RequestException:
        return {}


# ------------------------------------------------------------------------------------------------------- the API


def call(method: str, path: str, body: dict | None = None, key: str | None = None, picture: tuple | None = None, tries: int = TRIES):
    """One call to the API, answered.

    With no answer, the same call is sent again under the same Idempotency-Key, so nothing is ordered or charged twice.
    A redirect is never followed from here: the API key goes to the API and nowhere else.
    """
    secret = os.environ.get("LOOPLING_API_KEY", "").strip()
    if not secret:
        raise Stop(f"Set LOOPLING_API_KEY first. Make a key at {KEYS}")
    if not re.fullmatch(r"[!-~]+", secret):
        raise Stop("LOOPLING_API_KEY holds a character no key has. Copy the key again.")

    def signed(request):  # (as `auth`, so a ~/.netrc never puts another password in its place)
        request.headers["Authorization"] = f"Bearer {secret}"
        return request

    headers = {"User-Agent": AGENT, "Accept": "application/json", **({"Idempotency-Key": key} if key else {})}
    why = ""
    for tried in range(1, tries + 1):
        pause = 2.0**tried
        try:
            answer = requests.request(
                method, API + path, json=body, files={"file": picture} if picture else None, headers=headers,
                auth=signed, allow_redirects=False, timeout=(20, 180),
            )
            said = {} if answer.is_redirect and path.endswith("/content") else answer.json()
        except (requests.RequestException, ValueError) as err:
            if "CERTIFICATE_VERIFY_FAILED" in str(err):  # (any other fault of the line can come after the call went out)
                raise CutOff(f"The certificate of {API} could not be checked, so nothing is sent to it.")
            why = type(err).__name__
        else:
            if answer.status_code < 400:
                return answer
            error = said.get("error") if isinstance(said, dict) and isinstance(said.get("error"), dict) else {}
            asked = answer.headers.get("Retry-After", "")
            pause = float(asked) if asked.isdigit() else pause
            # (a key here is made of the order itself, so a conflict is that same order, still being written down)
            busy = answer.status_code in (429, 500, 502, 503, 504) or error.get("code") == "idempotency_conflict"
            if not busy or (pause > 120 and tries > 1):  # (one look of many is only missed, however long it was told to wait)
                raise Refused(answer.status_code, error)
            why = str(Refused(answer.status_code, error))
        if tried < tries:
            if tried == 1:
                print("No answer yet. Trying again.")
            time.sleep(pause)
    raise CutOff(f"No answer from {API} ({why})")


def upload(where: str) -> str:
    """A picture's address as it is, or the id the API gives a file of yours. The file's own name stays here."""
    if re.match(r"https?://", where):
        return where
    path = pathlib.Path(where)
    try:
        if path.stat().st_size > MOST_BYTES:
            raise Stop(f"{path.name} is larger than {MOST_BYTES >> 20} MB, the most a picture may be.")
        data = path.read_bytes()
    except OSError as err:
        raise Stop(f"{where}: {err.strerror or err}")
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    kept = call("POST", "/files", picture=(f"picture{path.suffix.lower()}", data, kind)).json()
    if kept.get("kind") != "image":
        raise Stop(f"{path.name} is not a picture.")
    return kept["id"]


def order(body: dict, again: bool) -> dict:
    """The film of this script. The Idempotency-Key is made of the order itself: the text, the length, the frame, the
    size and the pictures. So the same command run twice is one film. A film that was turned down or failed is over, and
    the next one gets the next number."""
    same = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:40]
    for n in itertools.count(1):
        answer = call("POST", "/films", body, key=f"script-to-film-{same}-{n}")
        film = answer.json()
        if answer.headers.get("Idempotent-Replayed") != "true":
            print(f"Sent whole. The film is {film['id']}")
            return film
        if film["status"] not in ("cancelled", "failed") and not (again and film["status"] == "delivered"):
            print(f"The studio has this script already. The film is {film['id']}" + (" (a new one: --again)" if film["status"] == "delivered" else ""))
            return film


def look(film_id: str, tries: int = TRIES) -> dict:
    return call("GET", f"/films/{film_id}", tries=tries).json()


def approve(film: dict, version: int | None) -> dict:
    """The yes: to one version of the script or, with none, to joining the acts of a long film, which costs nothing."""
    key = f"{film['id']}-" + (f"approve-{version}" if version is not None else "join")
    return call("POST", f"/films/{film['id']}/approve", {} if version is None else {"script_version": version}, key=key).json()


def turn_down(film: dict) -> int:
    """The no. It never pays anything: were there something to pay by now, the API refuses and says the figure."""
    try:
        call("POST", f"/films/{film['id']}/cancel", {"max_charge_usd": 0})
    except Refused as no:
        if no.code == "cancel_charge_moved":
            raise Stop(f"{no}\nTo stop the film and pay that: {DOCS}#sec-cancel")
        if no.code != "film_ended" or (film := look(film["id"]))["status"] != "cancelled":
            raise
        if film.get("charged_usd"):
            print(f"This film was cancelled before, and {usd(film['charged_usd'])} was charged for the seconds filmed.")
            return 0
        # (this same no, its first answer lost on the way)
    print("Turned down. Nothing was charged.")
    return 0


def save(film: dict, out: pathlib.Path) -> tuple[pathlib.Path, bool]:
    """The finished film, whole or not at all, and over no file that is already there: where it is, and whether it was
    written just now."""
    size = (film.get("video") or {}).get("size_bytes")

    def free() -> pathlib.Path:
        """The first name that nothing has, or that this very cut has already."""
        path = out
        for n in itertools.count(2):
            if not path.exists() or (size and path.is_file() and path.stat().st_size == size):
                return path
            path = out.with_name(f"{out.stem}-{n}{out.suffix}")

    path = free()
    if path.exists():
        return path, False
    part = out.with_name(f"{film['id']}-{os.urandom(4).hex()}.part")  # of this run alone: no other file has this name
    try:
        for tried in range(1, TRIES + 1):
            link = call("GET", f"/films/{film['id']}/content").headers["Location"]  # signed anew each time
            try:
                # The link is on another host and carries its own right: no API key goes with it.
                with requests.get(link, stream=True, timeout=(20, 180), headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}, auth=lambda r: r) as answer:
                    answer.raise_for_status()
                    whole = size or int(answer.headers.get("Content-Length") or 0)
                    with part.open("wb") as file:
                        for piece in answer.iter_content(1 << 20):
                            file.write(piece)
                if not whole or part.stat().st_size == whole:
                    path = free()  # as it is now: another film may have taken the name meanwhile
                    os.replace(part, path)
                    return path, True
            except requests.RequestException:
                pass
            except OSError as err:
                raise CutOff(f"{out} could not be written: {err.strerror or err}")
            if tried < TRIES:
                print("The download broke off. Trying again.")
                time.sleep(2.0**tried)
    finally:
        with contextlib.suppress(OSError):  # (once the film is in place there is no part left)
            part.unlink()
    raise CutOff("The download broke off each time. The film is safe at the studio.")


# ---------------------------------------------------------------------------------------------- what is on screen


def command(*words: str) -> str:
    """A command of this tool, as it is typed on this computer."""
    typed = ["python" if os.name == "nt" else "python3", sys.argv[0], *words]
    return subprocess.list2cmdline(typed) if os.name == "nt" else shlex.join(typed)


def day(stamp: str) -> str:
    """A time of the API's, on this computer's clock."""
    at = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()
    return f"{at:%B} {at.day}, {at:%H:%M}"


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def show_prices(seconds: int, frame: str, sizes: tuple, rates: dict) -> None:
    print(f"\nA film of {seconds:,} seconds, {frame}:")
    for size in sizes:
        if size in rates:
            print(f"{size:>7}  {usd(rates[size] * seconds):>9}   {usd(rates[size])} a second")
        else:
            print(f"{size:>7}  its price is at {PRICE_PAGE}, and the exact one comes with the script, before you pay")


def show_script(film: dict) -> None:
    """The studio's shooting script, all of it: what is filmed, what is said, and what the studio decided."""
    script = film["script"]
    sound = script.get("sound") or {}
    print(f"\n{script.get('title') or 'Untitled'}\nThe studio's shooting script, version {script['version']}\n")
    if film.get("continues"):
        print(f"It goes on from {film['continues']}.")
    for name, text in (("Idea", script.get("idea")), ("Look", script.get("look")), ("Music", sound.get("music")), ("Voice", sound.get("voice")), ("Effects", sound.get("effects"))):
        if text:
            print(f"{name}: {text}")
    at = 0.0
    for shot in script["shots"]:
        print(f"\nShot {shot['n']}, at {clock(at)}, {shot['seconds']:g} seconds\n{shot['picture']}")
        if shot.get("words"):
            print(f"{shot.get('speaker') or 'Voice'}: \"{shot['words']}\"")
        if shot.get("sound"):
            print(f"Sound: {shot['sound']}")
        at += shot["seconds"]
    nothing = (film.get("took_over") or {}).get("nothing")
    for name, lines in (
        ("What the studio decided", film.get("assumptions") or []),
        ("Pictures drawn with the script", [f"{each.get('name') or each.get('kind')}: {each['url']}" for each in script.get("pictures") or []]),
        ("Not used", [f"{each.get('person') or each['url']}: {each.get('detail')}" for each in film.get("materials") or [] if each.get("status") in ("not_used", "unreadable")]),
        ("From the film before", [f"nothing was taken over ({nothing})"] if nothing else []),
    ):
        if lines:
            print(f"\n{name}:\n" + "\n".join(f"- {line}" for line in lines))


def show_price(film: dict) -> None:
    price, waits = film["price"], film["awaiting_approval"]
    print(f"\nThe price of this film: {usd(price['usd'])}. {price.get('reason') or ''} {film['aspect_ratio']}, {film.get('resolution') or '1080p'}.")
    if film["seconds"] > IN_ACTS:
        print("Past 15 minutes a film is made in acts. Your yes pays for all of it. This tool joins the acts at the end, and that charges nothing more.")
    change = (film.get("changes") or [{}])[-1]  # asked for through the API since it was ordered: whether this script has it
    left_out = change.get("left_out") or []
    if waits.get("reason") == "change_not_applied":
        print(waits["message"])
    elif change.get("status") == "applied" and not left_out:
        print(f"Your last change is written into version {change['script_version']}.")
    elif change.get("status") == "kept_for_film":
        print("Your last change goes to the studio with the film. This script does not show it.")
    for left in left_out:
        print(f"Not in this script, from your last change: \"{left['note']}\" ({left['message']})")


def ways_on(film: dict, out: pathlib.Path | None) -> str:
    """How to answer later: the script waits, and nothing is charged."""
    until = film["awaiting_approval"].get("expires_at") or film["price"].get("expires_at")
    keep = ["--out", str(out)] if out else []
    return (
        f"Nothing is made and nothing is charged. The script waits for you{f' until {day(until)}' if until else ''}.\n"
        f"Make it:       {command('--resume', film['id'], '--approve', str(film['script']['version']), *keep)}\n"
        f"Turn it down:  {command('--resume', film['id'], '--cancel')}"
    )


def where_it_stands(film: dict) -> str:
    """A film on its way, in one line."""
    if film.get("held"):
        return film["held"].get("message") or "Other scripts of yours wait for a yes, so this one waits too."
    if film.get("waiting"):
        return "In line at the studio. It goes on by itself."
    if film["status"] == "scripting":
        return "The studio is writing its shooting script. Nothing is charged."
    if film["status"] == "delivered":
        return "Your change is being made."
    if film["status"] != "making":
        return "Waiting for the studio."
    making, acts = film.get("making") or {}, film.get("acts") or []
    shots, now = making.get("shots") or [], making.get("now")
    line = [f"{sum(act['state'] == 'ready' for act in acts)} of {len(acts)} acts made."] if acts else []
    line += [f"{sum(shot['state'] == 'filmed' for shot in shots)} of {len(shots)} shots filmed."] if shots else []
    line += [now.rstrip(".") + "."] if now else []
    line += [f"Expected {day(making['ready_at'])}."] if making.get("ready_at") else []
    return " ".join(line) or "The film is being made."


def cut_to_come(film: dict) -> bool:
    """Whether the film, or a newer cut of it, is still being made. A change whose price was approved while its free notes
    were being made starts after that cut is delivered: in between, the film reads delivered and the change making."""
    return film["status"] != "delivered" or any(change.get("status") == "making" for change in film.get("changes") or [])


def about_changes(film: dict) -> list[str]:
    """What this cut is not yet: the price that waits for a change asked for through the API, a new cut the studio makes by
    itself, and what of the last change is not in it, in the studio's words."""
    changes, waits = film.get("changes") or [], film.get("awaiting_approval") or {}
    said = [f"The new footage of your change is {usd(each['new_footage']['price_usd'])}. {waits['message']}" for each in changes if each["id"] == waits.get("change_id") and each.get("new_footage")]
    last = changes[-1] if changes else {}
    if film.get("new_cut"):
        said.append("The studio is making a new cut of this film, at no charge. This same command, later, brings it.")
    if last.get("status") == "failed":
        said.append("Your last change was not made, and nothing was charged for it.")
    said += [f"Not made, from your last change: \"{left['note']}\" ({left['message']})" for left in last.get("not_sent") or []]
    return said + [why["message"] for why in (last.get("error"), last.get("queued")) if why]


def about_lines(film: dict) -> list[str]:
    """What the studio heard when it held each spoken line of this cut against the script."""
    lines, spoken = film.get("lines"), any(shot.get("words") for shot in (film.get("script") or {}).get("shots") or [])
    if not lines or not spoken:
        return []

    def at(line):
        return ", ".join(f"{part} {line[part]}" for part in ("act", "shot") if line.get(part)).capitalize() or "One line"

    said = [f"{at(line)} is written \"{line['written']}\" and heard " + (f"\"{line['heard']}\"." if line.get("heard") else "without it.") for line in lines.get("not_as_written") or []]
    said += [f"{at(line)} has its earlier take again, so what your change asked of \"{line['written']}\" is not done." for line in lines.get("put_back") or []]
    if not lines.get("checked"):
        said.append("Not every spoken line could be checked against the script.")
    return said or ["Each spoken line was checked against the script, and none is heard otherwise."]


def drop_typed() -> None:
    """What was typed before a question stood on the screen is no answer to it: nobody says yes to a price not yet shown.
    An answer handed over by a program, not typed at a screen, stays."""
    if not sys.stdin or not sys.stdin.isatty():
        return
    if os.name == "nt":
        import msvcrt

        while msvcrt.kbhit():
            msvcrt.getwch()
    else:
        import termios

        termios.tcflush(sys.stdin, termios.TCIFLUSH)


def ask(question: str, answers):
    """What `answers` makes of a typed line, asked again while it is None. None when nobody answers."""
    drop_typed()
    for _ in range(5):
        try:
            answer = answers(input(question).strip().lower())
        except (EOFError, RuntimeError):  # (the second where there is no input at all, `<&-` say)
            print()
            return None
        if answer is not None:
            return answer
    return None


# ------------------------------------------------------------------------------------------------------- the way


def new_film(asked: argparse.Namespace) -> dict:
    """What the script is, what it costs at each size, and the order. The studio writes its script; nothing is charged."""
    text = read_script(asked.script)
    pages = pages_in(text)
    print(f"{asked.script.name}: {characters(text):,} characters, about {max(pages, 0.1):.1f} screenplay pages.")
    frame, seconds, size = asked.aspect or FRAMES[0], asked.seconds, asked.resolution
    sizes = ("1080p",) if frame == "21:9" else SIZES  # (that frame is made at 1080p only)
    if size and size not in sizes:
        raise Stop(f"{frame} is made at 1080p only.")
    rates, shown = live_rates(), None

    if seconds is None:
        reads = max(5, round(pages * 12) * 5)
        shown = max(SHORTEST, min(LONGEST, reads))
        print(f"A screenplay page usually reads as about a minute, so this text as about {clock(reads)}." + f" One film runs up to {LONGEST // 60} minutes." * (reads > LONGEST))
        show_prices(shown, frame, sizes, rates)
        seconds = ask(
            f"\nHow many seconds should the film run, {SHORTEST} to {LONGEST}? Enter takes {shown}: ",
            lambda typed: shown if not typed else int(typed) if typed.isdecimal() and SHORTEST <= int(typed) <= LONGEST else None,
        )
    if seconds and seconds != shown:
        show_prices(seconds, frame, sizes, rates)
    if seconds and not size:
        size = sizes[0] if len(sizes) == 1 else ask("\nWhich size, 720p or 1080p? ", lambda typed: {"720": "720p", "1080": "1080p"}.get(typed.rstrip("p")))
    if not seconds or not size:
        raise Stop("Nothing was ordered. Say the length with --seconds and the size with --resolution.")

    body = {"brief": text, "seconds": seconds, "aspect_ratio": frame, "resolution": size, "max_price_usd": 0}  # 0: it waits to be read
    if asked.continues:
        body["continues"] = asked.continues
    pictures = [{"url": upload(where), "person": name} for name, where in asked.character] + [{"url": upload(where)} for where in asked.picture]
    if pictures:
        body["references"] = pictures
    print()
    return order(body, asked.again)


def decide(film: dict, asked: argparse.Namespace, out: pathlib.Path | None) -> dict | None:
    """The script, the exact price and the answer: the film after a yes, or None where it stops here."""
    script = film.get("script") or {}
    if not script.get("shots"):
        raise Stop(f"{film['id']} has no shooting script to show, so nothing can be approved here: {DOCS}#sec-approve")
    version, price = script["version"], usd(film["price"]["usd"])
    if asked.approve != version:
        show_script(film)
    show_price(film)
    if asked.quote:
        print("\n" + ways_on(film, out))
        return None
    if asked.approve not in (None, version):
        raise Stop(f"\nThe script is at version {version} now, not {asked.approve}. Read it above.\n{ways_on(film, out)}")
    yes = asked.approve == version or ask(f"\nMake this film for {price}? Type yes or no: ", {"yes": True, "no": False}.get)
    if yes is None:
        raise Stop(f"No answer.\n{ways_on(film, out)}")
    if not yes:
        turn_down(film)
        return None
    try:
        film = approve(film, version)
    except Refused as no:
        if no.status == 402:
            where = f"Raise the key's limit: {KEYS}" if no.code == "key_ink_limit_reached" else f"Add funds: {BILLING}"
            raise Stop(f"{no}\n{where}\n{ways_on(film, out)}")
        now = look(film["id"])
        if (now["status"], (now.get("script") or {}).get("version")) == ("awaiting_approval", version):
            raise
        print(no)  # it moved on while it was being read, to another version say: that is what stands now
        return now
    print(f"Approved. {price} is held, and charged when the film is delivered.")
    return film


def follow(film: dict, asked: argparse.Namespace, out: pathlib.Path | None) -> int:
    """From wherever the film stands to the end, or to the question only the person can answer."""
    said, watched, missed = "", False, 0
    while cut_to_come(film):
        if film["status"] in ("failed", "cancelled"):
            why = (film.get("error") or {}).get("message") or f"The film ended: {film['status']}."
            raise Stop(why if "charged" in why else f"{why} {'Charged ' + usd(film['charged_usd']) if film.get('charged_usd') else 'Nothing was charged'}.")
        if film["status"] == "awaiting_approval":
            if film["awaiting_approval"]["reason"] != "acts_ready":
                film = decide(film, asked, out)
                if film is None:
                    return 0
                continue
            print("Every act is made. Joining them into one film: nothing more is charged.")
            film = approve(film, None)
        watch = (film.get("making") or {}).get("watch_url")
        if watch and not watched:
            print(f"Watch it being made: {watch}")
            watched = True
        line = where_it_stands(film)
        if line != said:
            print(line)
            said = line
        time.sleep(float(PACE) if PACE else 60 if film["status"] == "making" else 15)
        try:
            film, missed = look(film["id"], tries=1), 0
        except CutOff:
            missed += 1
            if missed == 1:
                print("No answer just now. The studio goes on, and this looks again.")
            if missed == 120:
                raise
    if out is None:
        name = re.sub(r"\W+", "-", (film.get("script") or {}).get("title") or "").strip("-").lower()
        out = pathlib.Path(f"{name or film['id']}.mp4")
    path, new = save(film, out)
    credit = f", and {usd(film['credit_usd'])} of loopling 1.1 credit" if film.get("credit_usd") else ""
    credit += ", its changes included" if any(change.get("charged_usd") for change in film.get("changes") or []) else ""
    print(f"\n{'Saved' if new else 'Here already:'} {path}, {path.stat().st_size / 1e6:,.1f} MB. Charged {usd(film.get('charged_usd') or 0)}{credit}.")
    for line in about_changes(film) + about_lines(film):
        print(line)
    print(f"Voice-over, captions, music and edit are free to change. Footage made again is priced by its seconds: {DOCS}#sec-changes")
    same = [word for name, value in (("--aspect", film.get("aspect_ratio")), ("--resolution", film.get("resolution"))) if value for word in (name, value)]
    print(f"The next episode, with the same characters: {command('next.fountain', *same, '--continues', film['id'])}")
    return 0


# ------------------------------------------------------------------------------------------------------ the command


def film_id(text: str) -> str:
    if not re.fullmatch(r"film_\w+", text, re.A):
        raise argparse.ArgumentTypeError("a film's id starts with film_")
    return text


def length(text: str) -> int:
    if not text.isdecimal() or not SHORTEST <= int(text) <= LONGEST:
        raise argparse.ArgumentTypeError(f"a film runs a whole number of seconds, {SHORTEST} to {LONGEST}")
    return int(text)


def named(text: str) -> tuple[str, str]:
    name, _, where = text.partition("=")
    if not name.strip() or not where.strip():
        raise argparse.ArgumentTypeError('write it as NAME=PICTURE, "Ruth=ruth.jpg" say')
    return name.strip(), where.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("script", nargs="?", type=pathlib.Path, help="your script: " + ", ".join(READS))
    parser.add_argument("--seconds", type=length, help=f"how long the film runs, {SHORTEST} to {LONGEST} (asked when left out)")
    parser.add_argument("--aspect", choices=FRAMES, help="the frame (16:9 when left out)")
    parser.add_argument("--resolution", choices=SIZES, help="the size, each at its own price (asked when left out)")
    parser.add_argument("--character", action="append", type=named, default=[], metavar="NAME=PICTURE", help="what somebody in the script looks like: a file, or an https address")
    parser.add_argument("--picture", action="append", default=[], help="what else the film should show, a product or a place: a file, or an https address")
    parser.add_argument("--continues", type=film_id, metavar="FILM", help="the film this one goes on from, with the same characters")
    parser.add_argument("--quote", action="store_true", help="stop at the shooting script and its price")
    parser.add_argument("--again", action="store_true", help="make a new film of a script that is filmed already")
    parser.add_argument("--text", action="store_true", help="show the text as it would be sent, and order nothing")
    parser.add_argument("--resume", type=film_id, metavar="FILM", help="pick a film up again, wherever it stands")
    parser.add_argument("--approve", type=int, metavar="VERSION", help="with --resume: the yes, to the script version you read")
    parser.add_argument("--cancel", action="store_true", help="with --resume: the no")
    parser.add_argument("--out", type=pathlib.Path, metavar="MP4", help="where the film is saved (here, under the script's name)")
    asked = parser.parse_args(argv)
    if bool(asked.script) == bool(asked.resume):
        parser.error("give a script file, or --resume and a film's id")
    if asked.resume and any((asked.seconds, asked.aspect, asked.resolution, asked.character, asked.picture, asked.continues, asked.again, asked.text)):
        parser.error("--resume takes the film as it was ordered: --quote, --approve, --cancel and --out are all that go with it")
    if asked.script and (asked.approve is not None or asked.cancel):
        parser.error("--approve and --cancel go with --resume")
    if asked.quote + (asked.approve is not None) + asked.cancel > 1:
        parser.error("--quote, --approve and --cancel are three answers: give one")

    for stream in (sys.stdout, sys.stderr):  # a script in any language prints on any screen, line by line
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8" if os.name == "nt" else None, errors="replace", line_buffering=True)
    film, out = None, asked.out
    try:
        if asked.text:
            print(read_script(asked.script))
            return 0
        if requests is None:
            raise Stop("This needs the requests package: python3 -m pip install requests")
        if out is None and asked.script:
            out = pathlib.Path(asked.script.stem + ".mp4")
        elif out is not None and not out.parent.is_dir():
            raise Stop(f"There is no folder {out.parent}")
        elif out is not None and out.is_dir():
            raise Stop(f"{out} is a folder. Say the film's own name too, --out {out / 'film.mp4'} for one.")
        film = look(asked.resume) if asked.resume else new_film(asked)
        return turn_down(film) if asked.cancel else follow(film, asked, out)
    except BrokenPipeError:  # whoever was reading has gone, `| head` say: the film goes on, and there is nobody to tell
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        print("\nStopped here. " + ("The studio goes on without this window." if film else "The same command goes on from here."), file=sys.stderr)
        code = 130
    except Stop as stop:
        print(stop, file=sys.stderr)
        if isinstance(stop, Refused) and stop.status in (401, 402):
            print(f"Your keys: {KEYS}" if stop.status == 401 else f"Add funds: {BILLING}", file=sys.stderr)
        if not isinstance(stop, (CutOff, Refused)):
            return 1
        code = 1
    if film:
        print(f"Pick it up again: {command('--resume', film['id'], *(['--out', str(out)] if out else []))}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
