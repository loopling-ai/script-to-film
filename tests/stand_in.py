#!/usr/bin/env python3
"""A stand-in for loopling's Studio API, on this computer: nothing is ordered, nothing is filmed, nothing is charged.

    python3 tests/stand_in.py

It prints the lines that point script_to_film.py, or your own code, at it. It answers as the contract says
(https://loopling.ai/developers/docs/films.md), refusals included, and a film moves on one step at each look at it. Its
shooting script only deals your own text out to shots, and the MP4 it gives back holds no film.

To see how a program behaves when things go wrong:
    --lose order,approve,look,cancel   do the call, but lose its answer, once each
    --lose download                    break the download off halfway, once
    --fail script | film               end the film as failed, while its script is written or while it is made
    --balance 5                        what the account holds, in dollars
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "lpl_stand_in"
RATES = {"720p": 0.30, "1080p": 0.45}
FRAMES = ("16:9", "9:16", "21:9", "4:3", "3:4", "1:1")
FIELDS = {  # of each call: any other is refused, and nothing is done
    "/films": ("brief", "max_price_usd", "seconds", "aspect_ratio", "resolution", "reference_image_urls", "reference_video_url", "edit_video_url",
               "previs", "references", "continues", "metadata", "webhook_url"),
    "/approve": ("script_version", "max_price_usd"), "/cancel": ("max_charge_usd",), "/changes": ("notes", "max_price_usd", "references", "act", "at"),
}
MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"This is a stand-in, not a film. " * 4096


def mp4(film: dict) -> bytes:
    """What stands for this cut of this film: no two are the same file, nor of the same size."""
    return MP4 + f"{film['id']}, cut {film['cut']}".encode() + b"." * (int(film["id"][5:], 16) * 100 + film["cut"])


class No(Exception):
    """A refusal, in the API's shape."""

    def __init__(self, status: int, kind: str, code: str, message: str, headers: dict | None = None, **fields):
        self.status, self.headers = status, headers or {}
        self.body = {"error": {"type": kind, "code": code, "message": message, "request_id": "stand-in", **fields}}


def bad(code: str, message: str, param: str | None = None) -> No:
    return No(400, "invalid_request_error", code, message, **({"param": param} if param else {}))


def conflict(code: str, message: str, **fields) -> No:
    return No(409, "invalid_request_error", code, message, **fields)


def money(amount: float) -> str:
    return f"${amount:,.2f}"


def parts_of(kind: str, raw: bytes) -> list[tuple[str, str | None, bytes]]:
    """A multipart form's parts, each as its field, its file's name when it is a file, and its bytes."""
    mark = re.search(r'boundary="?([^";]+)', kind)
    if not mark:
        raise bad("invalid_multipart", "The body is not multipart/form-data with a boundary.")
    found = []
    for part in (b"\r\n" + raw).split(b"\r\n--" + mark[1].encode())[1:-1]:
        head, _, data = part.partition(b"\r\n\r\n")
        file = re.search(rb'filename="([^"]*)"', head)
        found.append((re.search(rb'\bname="([^"]*)"', head)[1].decode(), file and file[1].decode(), data))
    return found


def later(days: int = 7) -> str:
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Studio:
    """What the API remembers, and what it was sent."""

    def __init__(self, lose=(), fail: str | None = None, balance: float = 1000.0):
        self.films: dict[str, dict] = {}
        self.keys: dict[str, tuple] = {}
        self.files: dict[str, bytes] = {}
        self.calls: list[tuple] = []  # (method, path, headers, body), as they came
        self.lose, self.fail, self.balance = list(lose), fail, balance
        self.refuse: list[No] = []  # the next calls are refused with these, whatever they are
        self.rewrites = 0  # so many yeses find that the script was rewritten a moment before
        self.signed = 0

    # ---- a film is ordered

    def create(self, body: dict, key: str | None) -> tuple[dict, bool]:
        brief = (body.get("brief") or "").strip() if isinstance(body.get("brief"), str) else ""
        if not brief:
            raise bad("missing_required_parameter", "brief is required: what the film is, in your own words.", "brief")
        size = len(brief.encode("utf-16-le", "surrogatepass")) // 2
        if size > 64_000:
            raise bad("too_long", f"brief must be at most 64,000 characters (UTF-16 code units: a character past U+FFFF, such as an emoji, counts 2); this one is {size:,}.", "brief")
        seconds, frame, resolution = body.get("seconds", 30), body.get("aspect_ratio", "16:9"), body.get("resolution", "1080p")
        if isinstance(seconds, bool) or not isinstance(seconds, int) or not 15 <= seconds <= 2400:
            raise bad("invalid_value", "seconds must be a whole number from 15 to 2400.", "seconds")
        if frame not in FRAMES:
            raise bad("invalid_value", f"aspect_ratio must be one of {', '.join(FRAMES)}.", "aspect_ratio")
        if resolution not in RATES:
            raise bad("invalid_value", "resolution must be one of 1080p, 720p.", "resolution")
        if frame == "21:9" and resolution == "720p":
            raise bad("invalid_value", "resolution 720p is not made at aspect_ratio 21:9. Send 1080p, or another aspect_ratio.", "resolution")
        if key in self.keys:
            film, sent = self.keys[key]
            if sent != body:
                raise conflict("idempotency_conflict", "This Idempotency-Key already belongs to a different request.")
            return self.films[film], True
        before = body.get("continues")
        if before is not None:
            if before not in self.films:
                raise bad("invalid_value", "continues must be the id of one of your films: no film with this id exists on this account.", "continues")
            if self.films[before]["status"] not in ("making", "delivered"):
                raise conflict("film_not_settled", f"A film goes on from one whose script is approved, and the script of {before} is not (its status is {self.films[before]['status']}): send this film once that one is being made.", param="continues")
        references = [each if isinstance(each, dict) else {"url": each} for each in body.get("references") or []]
        for each in references:
            if each["url"].startswith("file_") and each["url"] not in self.files:
                raise bad("file_not_found", "This file is not one of yours, was deleted, or is past its days.", "references")
        price = round(seconds * RATES[resolution], 2)
        if body.get("max_price_usd") != 0 and seconds <= 900 and price > self.balance:  # it would start by itself, so it is weighed now
            raise No(402, "insufficient_ink_error", "insufficient_ink", f"This film is {money(price)} and this account has {money(self.balance)}. Nothing was made.", seconds=seconds, usual_usd=price, low_usd=price, high_usd=price, available_usd=self.balance)
        film = {
            "id": f"film_{len(self.films) + 1:032x}", "object": "film", "status": "queued", "brief": brief, "seconds": seconds, "aspect_ratio": frame,
            "resolution": resolution, "continues": before, "max_price_usd": body.get("max_price_usd"), "webhook_url": body.get("webhook_url"),
            "materials": [{"url": each["url"], "note": each.get("note"), "person": each.get("person"), "given_in": "references", "status": "sent", "taken_as": "image", "detail": "Sent to the studio as one of your images."} for each in references],
            "estimate": {"seconds": seconds, "usual_usd": price, "low_usd": price, "high_usd": price, "volume_tier": "standard"},
            "price": None, "assumptions": [] if "aspect_ratio" in body else ["Frame: 16:9 (wide), as none was given."],
            "script": None, "changes": [], "cut": 0, "charged_usd": None, "cancel": {"charge_usd": 0, "filmed_seconds": 0}, "lines": None,
        }
        self.films[film["id"]] = film
        if key:
            self.keys[key] = (film["id"], body)
        return film, False

    # ---- time passes: one step at each look

    def look(self, film: dict) -> dict:
        status = film["status"]
        if status == "queued":
            film["status"] = "scripting"
        elif status == "scripting":
            if self.fail == "script":
                return self.end(film, "failed", "script_failed", "The studio could not write a script for this brief. Nothing was charged.")
            self.write(film)
        elif status == "making":
            self.make(film)
        elif status == "delivered":
            for change in film["changes"]:
                if (change["new_footage"] or {}).get("answer"):
                    self.act_on(film, change, change["new_footage"].pop("answer") == "approved")
        return film

    def write(self, film: dict) -> None:
        """The text dealt out to shots, in its own order: a block that starts with a cue in capitals is a speech, a
        scene's heading goes with what follows it, and a title page gives the title."""
        shots: list[dict] = []
        titled, heading = re.match(r"title:(.*)", film["brief"], re.I), ""
        blocks = [block.strip() for block in re.split(r"\n\s*\n", film["brief"]) if block.strip()]
        for block in blocks[1:] if titled and len(blocks) > 1 else blocks:
            cue, _, words = block.partition("\n")
            text, words = heading + " ".join(block.split()), " ".join(words.split())
            heading = ""
            if re.match(r"(int|ext)[./]", block, re.I) and not words and block != blocks[-1]:
                heading = f"{text}. "
                continue
            speech = {"speaker": cue, "words": words} if words and cue == cue.upper() and shots else {}
            if speech and "words" not in shots[-1]:
                shots[-1].update(speech)
            elif len(shots) < film["seconds"] // 5:
                shots.append({"picture": shots[-1]["picture"], **speech} if speech else {"picture": text})
            else:
                shots[-1]["picture"] += " " + text
        each, rest = divmod(film["seconds"], len(shots))
        shots = [{"n": n, "seconds": each + (rest if n == len(shots) else 0), **shot} for n, shot in enumerate(shots, 1)]
        price = film["estimate"]["usual_usd"]
        film["script"] = {
            "version": (film["script"] or {}).get("version", 0) + 1, "title": (titled and titled[1].strip()) or "A stand-in's script", "idea": "Your own text, dealt out to shots.",
            "look": " ".join(["As the text says.", *(f"And your note: {note}" for change in film["changes"] for note in change["notes"])]), "sound": {"music": "None here", "voice": "Each speaker in their own", "effects": "None here"}, "shots": shots,
        }
        film["price"] = {
            "usd": price, "list_usd": price, "volume_tier": "standard", "percent_off": 0, "grade": "normal", "usual_usd": price,
            "reason": f"{film['seconds']:,} seconds at {money(RATES[film['resolution']])} a second.", "expires_at": later(),
        }
        for change in film["changes"]:
            if change["status"] == "rewrite":
                change.update(status="applied", script_version=film["script"]["version"])
        cap = film["max_price_usd"]
        if film["seconds"] <= 900 and (cap is None or cap in ("usual", "high") or price <= cap) and price <= self.balance:
            return self.start(film)
        reason = "over_ceiling" if isinstance(cap, (int, float)) and price > cap else "insufficient_balance" if price > self.balance else "script_ready"
        film["status"] = "awaiting_approval"
        film["awaiting_approval"] = {
            "reason": reason, "expires_at": later(),
            "message": f"This film is {money(price)}, and your max_price_usd is {money(cap or 0)}. {film['price']['reason']} Approve it with POST /v1/films/{film['id']}/approve, or let the price lapse at expires_at: nothing is charged then.",
        }

    def start(self, film: dict) -> None:
        film.update(status="making", making={"now": "Filming shot 1", "ready_at": None, "news": [], "shots": [{"n": shot["n"], "state": "to_come"} for shot in film["script"]["shots"]]})
        film.pop("awaiting_approval", None)
        if film["seconds"] > 900:
            count = -(-film["seconds"] // 180)
            film["acts"] = [{"n": n, "title": f"Act {n}", "seconds": min(180, film["seconds"] - 180 * (n - 1)), "state": "making" if n == 1 else "waiting", "cut": None} for n in range(1, count + 1)]
            film["making"].update(shots=[], now="Making act 1")
        else:
            film["making"]["watch_url"] = f"https://film.loopling.ai/stand-in-{film['id'][-4:]}"

    def make(self, film: dict) -> None:
        making = film["making"]
        parts = film.get("acts") or making["shots"]
        todo = [part for part in parts if part["state"] not in ("ready", "filmed")]
        if self.fail == "film" and len(todo) < len(parts):
            film.pop("making")
            return self.end(film, "failed", "film_failed", "The studio could not finish this film. Nothing was charged.")
        if todo:
            done, what = ("ready", "Making act") if film.get("acts") else ("filmed", "Filming shot")
            todo[0]["state"] = done
            making["now"] = f"{what} {todo[1]['n']}" if len(todo) > 1 else "Cutting the film together"
            seconds = sum(part["seconds"] for part in (film.get("acts") or film["script"]["shots"])[:len(parts) - len(todo) + 1])
            film["cancel"] = {"charge_usd": round(seconds * RATES[film["resolution"]], 2), "filmed_seconds": seconds} if len(todo) > 1 else None
            if len(todo) == 1 and film.get("acts"):
                film.update(status="awaiting_approval", awaiting_approval={
                    "reason": "acts_ready", "expires_at": later(),
                    "message": f"Waiting for your approval to join the acts: every act of this film is made. Approve it with POST /v1/films/{film['id']}/approve to join them into the film, at no further charge. With no answer they are joined by themselves at expires_at.",
                })
            return
        film["cut"] += 1
        for change in film["changes"]:
            if change["status"] == "making" and "answer" not in (change["new_footage"] or {}):
                change.update(status="delivered", charged_usd=(change["new_footage"] or {}).get("price_usd", 0))
        film.update(status="delivered", charged_usd=film["price"]["usd"] + sum(change.get("charged_usd", 0) for change in film["changes"]), cancel=None, lines={"checked": True, "not_as_written": [], "put_back": []},
                    video={"url": f"https://loopling.ai/v1/films/{film['id']}/content", "content_type": "video/mp4", "size_bytes": len(mp4(film))})

    def end(self, film: dict, status: str, code: str, message: str) -> dict:
        if film["status"] == "making":  # what was held for it comes back, less what it cost
            self.balance = round(self.balance + film["price"]["usd"] - (film["charged_usd"] or 0), 2)
        film.pop("awaiting_approval", None)
        film.update(status=status, error={"code": code, "message": message}, cancel=None)
        return film

    # ---- what a person does with it

    def approve(self, film: dict, body: dict, key: str | None) -> tuple[dict, bool]:
        if key and self.keys.get(f"{film['id']} {key}") == ("approve", body):
            return film, True
        if "awaiting_approval" not in film:
            raise conflict("not_awaiting_approval", "Nothing on this film waits for approval.")
        if "change_id" in film["awaiting_approval"]:  # a change of the finished film, at its own price
            self.answer(film, True)
        elif film["awaiting_approval"]["reason"] == "acts_ready":
            film.update(status="making", making={**film["making"], "now": "Joining the acts."})
            film.pop("awaiting_approval")
        else:
            if self.rewrites:
                self.rewrites -= 1
                self.write(film)
            named, version = body.get("script_version"), film["script"]["version"]
            if named is not None and named != version:
                raise conflict("script_version_stale", f"This film’s script is at version {version}, not {named}. Nothing was approved. Read the film again, then approve with {{\"script_version\": {version}}} if that is the script you want made.", param="script_version", script_version=version)
            price = film["price"]["usd"]
            if price > self.balance:
                raise No(402, "insufficient_ink_error", "insufficient_ink", f"This film is {money(price)} and this account has {money(self.balance)}. Nothing was held. Approve it once the balance covers it.", price_usd=price, available_usd=self.balance)
            self.balance -= price
            self.start(film)
        if key:
            self.keys[f"{film['id']} {key}"] = ("approve", body)
        return film, False

    def answer(self, film: dict, yes: bool) -> None:
        """The yes or the no to a change's price. Said while its free notes are being made, it is kept until their cut is in."""
        waits = film.pop("awaiting_approval")["change_id"]
        change = next(change for change in film["changes"] if change["id"] == waits)
        if film["status"] == "making":
            change["status"], change["new_footage"]["answer"] = "making", "approved" if yes else "turned_down"
        else:
            self.act_on(film, change, yes)

    def act_on(self, film: dict, change: dict, yes: bool) -> None:
        if yes:
            self.balance = round(self.balance - change["new_footage"]["price_usd"], 2)
            change["status"] = film["status"] = "making"
        else:
            change.update(status="cancelled", charged_usd=0)

    def cancel(self, film: dict, body: dict) -> dict:
        if "change_id" in film.get("awaiting_approval", {}):  # the price of a change of the finished film: the film stands
            self.answer(film, False)
            return film
        if film["status"] in ("delivered", "failed", "cancelled"):
            raise conflict("film_ended", "This film has ended already.")
        now = film["cancel"]
        if not now:
            raise conflict("film_cut_out", "Every shot of this film is filmed: it is being finished and delivered, and can no longer be cancelled.")
        if body.get("max_charge_usd") is not None and now["charge_usd"] > body["max_charge_usd"]:
            raise conflict("cancel_charge_moved", f"Cancelling this film now costs {money(now['charge_usd'])}, for {now['filmed_seconds']} seconds filmed: more than your max_charge_usd. Nothing was cancelled.", param="max_charge_usd", **now)
        film["charged_usd"] = now["charge_usd"]
        return self.end(film, "cancelled", "cancelled", "Cancelled by request.")

    def change(self, film: dict, body: dict) -> dict:
        notes = body.get("notes")
        notes = [notes] if isinstance(notes, str) else notes
        if not notes:
            raise bad("missing_required_parameter", "notes is required: what to change, in your own words.", "notes")
        if film["status"] in ("making", "queued"):
            raise conflict("change_at_work" if film["changes"] else "no_cut_yet", "This film is being made: send the change once it is delivered.")
        change = {"id": f"chg_{len(film['changes']) + 1:024x}", "notes": notes, "free_notes": [], "new_footage": None, "script_version": None, "left_out": []}
        film["changes"].append(change)
        if film["status"] == "delivered":  # here a note that asks for "shot 2 again" is new footage, and every other needs none
            seconds = {shot["n"]: shot["seconds"] for shot in film["script"]["shots"]}
            again = {note: int(found[1]) for note in notes if (found := re.search(r"\bshot (\d+) again\b", note, re.I)) and int(found[1]) in seconds}
            change.update(status="making", free_notes=[note for note in notes if note not in again])
            if again:
                counted = sum(seconds[n] for n in set(again.values()))
                change["new_footage"] = {"notes": list(again), "seconds": counted, "price_usd": round(counted * RATES[film["resolution"]], 2)}
                if body.get("max_price_usd") is not None and change["new_footage"]["price_usd"] > body["max_price_usd"]:
                    change["status"] = "awaiting_approval"
                    film["awaiting_approval"] = {
                        "reason": "over_ceiling", "change_id": change["id"], "expires_at": later(),
                        "message": f"Waiting for your approval of the price: it is above max_price_usd. Approve it with POST /v1/films/{film['id']}/approve, or let the price lapse at expires_at: nothing is charged then.",
                    }
            if change["free_notes"] or change["status"] == "making":
                film["status"] = "making"
        else:
            change["status"] = "rewrite"
            film["status"] = "scripting"
            film.pop("awaiting_approval", None)
        return film

    def upload(self, parts: list) -> dict:
        found = [(name, data) for field, name, data in parts if field == "file" and name]
        if not found:
            raise bad("missing_file", "Send the file in a part named file.")
        filename, data = found[0]
        image = data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"
        if not image and b"\0" in data:
            raise bad("unsupported_file", "No film can use this file: it is not an image, a video, a recording or a readable document.")
        name = f"file_{hashlib.sha256(data).hexdigest()[:32]}"
        self.files[name] = data
        return {"id": name, "object": "file", "kind": "image" if image else "document", "bytes": len(data), "filename": filename}

    def price_page(self) -> str:
        offers = [{"@type": "Offer", "name": f"A film, 30 s at {size}", "price": f"{30 * rate:.2f}", "priceCurrency": "USD"} for size, rate in RATES.items()]
        data = {"@context": "https://schema.org", "@type": "Service", "name": "Films", "hasOfferCatalog": {"@type": "OfferCatalog", "itemListElement": offers}}
        return f'<!doctype html><title>Prices</title><script type="application/ld+json">{json.dumps(data)}</script>'


class Handler(BaseHTTPRequestHandler):
    studio: Studio
    store = ""  # where finished films are kept: another host than the API's

    def log_message(self, *_):
        pass

    def answer(self, status: int, body, headers: dict | None = None, cut: bool = False) -> None:
        data = body if isinstance(body, bytes) else body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", **(headers or {})}.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data[: len(data) // 2] if cut else data)
        self.close_connection = cut or self.close_connection

    def handle_any(self) -> None:
        studio, path = self.studio, self.path
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        studio.calls.append((self.command, path, dict(self.headers), raw))
        if path.startswith("/signed/"):
            cut = "download" in studio.lose and not studio.lose.remove("download")
            film = studio.films[re.search(r"film_\w+", path)[0]]
            return self.answer(200, mp4(film), {"Content-Type": "video/mp4"}, cut)
        if path == "/pricing":
            return self.answer(200, studio.price_page(), {"Content-Type": "text/html; charset=utf-8"})
        try:
            what, status, body, headers = self.api(path, raw)
        except No as no:
            return self.answer(no.status, no.body, no.headers)
        if what in studio.lose:  # done, and its answer lost on the way
            studio.lose.remove(what)
            self.close_connection = True
            return self.connection.close()
        self.answer(status, body, headers)

    def api(self, path: str, raw: bytes) -> tuple:
        studio, key = self.studio, self.headers.get("Idempotency-Key")
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            raise No(401, "authentication_error", "invalid_api_key", "The API key is missing, unknown, revoked or expired.")
        if studio.refuse:
            raise studio.refuse.pop(0)
        kind = self.headers.get("Content-Type") or ""
        parts = parts_of(kind, raw) if kind.startswith("multipart/") else []
        if (self.command, path) == ("POST", "/v1/files"):
            return "file", 201, studio.upload(parts), {}
        try:
            body = {field: json.loads(data) if field in ("seconds", "max_price_usd", "references", "metadata") else data.decode() for field, _, data in parts} if parts else json.loads(raw or b"{}")
        except ValueError:
            raise bad("invalid_json", "The request body is not valid JSON.")
        takes = FIELDS.get(re.sub(r".*/", "/", path), ())
        for name in body:
            if name not in takes:
                raise bad("unsupported_parameter", f'The parameter "{name}" is not supported by this API. This call takes {", ".join(takes)}.', name)
        if (self.command, path) == ("POST", "/v1/films"):
            film, replayed = studio.create(body, key)
            return "order", 202, film, {"Idempotent-Replayed": "true"} if replayed else {}
        found = re.fullmatch(r"/v1/films/(film_\w+)(/approve|/cancel|/changes|/content)?", path)
        if not found or found[1] not in studio.films:
            raise No(404, "not_found_error", "film_not_found", "No film with this id exists on this account.")
        film, what = studio.films[found[1]], (found[2] or "/look")[1:]
        if what == "approve":
            film, replayed = studio.approve(film, body, key)
            return what, 200, film, {"Idempotent-Replayed": "true"} if replayed else {}
        if what == "content":
            if film["status"] != "delivered":
                raise conflict("film_not_delivered", "This film has no delivered video yet.")
            studio.signed += 1
            return what, 302, b"", {"Location": f"{self.store}/signed/{film['id']}.mp4?signature={studio.signed}"}
        return what, 200, {"look": studio.look, "cancel": lambda f: studio.cancel(f, body), "changes": lambda f: studio.change(f, body)}[what](film), {}

    do_GET = do_POST = handle_any


class StandIn:
    """The API and, on another port, the store the finished films are on."""

    def __init__(self, studio: Studio | None = None, port: int = 0):
        self.studio = studio or Studio()
        kept = ThreadingHTTPServer(("127.0.0.1", 0), type("Store", (Handler,), {"studio": self.studio}))
        api = ThreadingHTTPServer(("127.0.0.1", port), type("Api", (Handler,), {"studio": self.studio, "store": f"http://127.0.0.1:{kept.server_port}"}))
        self.servers = (kept, api)
        self.address = f"http://127.0.0.1:{api.server_port}"
        for server in self.servers:
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--lose", type=lambda text: text.split(","), default=[], metavar="CALLS")
    parser.add_argument("--fail", choices=("script", "film"))
    parser.add_argument("--balance", type=float, default=1000.0)
    asked = parser.parse_args()
    here = StandIn(Studio(asked.lose, asked.fail, asked.balance), asked.port)
    print(f"In another window:\n\nexport LOOPLING_API_BASE={here.address}/v1 LOOPLING_API_KEY={KEY} LOOPLING_POLL_SECONDS=1\npython3 script_to_film.py examples/half-a-loaf.fountain --seconds 60 --aspect 9:16\n\nCtrl-C ends it.", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        here.close()


if __name__ == "__main__":
    main()
