# Script to film API

`POST https://loopling.ai/v1/films` takes a whole script and gives back a finished film as one MP4: every shot, character dialogue with each character in their own voice, the voice-over, an original score, the sound effects and the edit. One call makes all of it. There is nothing to stitch, and no second service for the sound.

This page is for building that into a product: what each call costs, every field that matters for a script, what comes back to read, the states of a film, webhooks, changes and the next episode. The whole contract is in the [film docs](https://loopling.ai/developers/docs/films) and, for a code generator, in [OpenAPI](https://loopling.ai/openapi.json).

## What each call costs

| Call | What it is for | What it costs |
| --- | --- | --- |
| `POST /v1/films` | Send a script | Nothing with `"max_price_usd": 0`: the film waits at its script for your yes |
| `GET /v1/films/{id}` | Read the script, the price and where the film stands | Nothing |
| `POST /v1/films/{id}/changes`, on a script | Have it written again with your notes | Nothing |
| `POST /v1/films/{id}/approve` | Say yes: the film is made | The film: <!-- prices:start rates -->$0.30 a second at 720p, $0.45 at 1080p<!-- prices:end --> |
| `POST /v1/films/{id}/approve`, once more | Join the acts of a film past 15 minutes | Nothing more |
| `POST /v1/films/{id}/cancel` | Say no, or stop a film being made | Nothing before a shot is filmed; then the seconds already filmed |
| `GET /v1/films/{id}/content` | Download the MP4 | Nothing |
| `POST /v1/films/{id}/changes`, on a finished film | Change the voice-over and its words, the captions, the music, the colours, the edit | Nothing |
| The same call | New footage, or footage made again | Its seconds at the film's own rate, priced before they are made |
| `POST /v1/files` | Upload a picture, a recording or a document | Nothing |

A film of one minute is <!-- prices:start film seconds=60 -->$18 at 720p or $27 at 1080p<!-- prices:end -->. The length and the size set the price, never the number of shots, voices or characters. It is held from your balance at the yes, and charged when the film is delivered. A film that fails costs nothing.

Send no `max_price_usd`, and a film up to 15 minutes is made at that price with no further call.

## Send a script

From a file, as a form. curl reads the script out of the file, so there is nothing to escape:

```bash
curl https://loopling.ai/v1/films \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Idempotency-Key: episode-1" \
  -F "brief=<my-script.fountain" \
  -F seconds=60 \
  -F aspect_ratio=9:16 \
  -F resolution=1080p \
  -F max_price_usd=0
```

The same fields go as JSON, as in the [README](../README.md). Either way the answer is `202` with the film: its `id`, its `status`, and its price in `estimate.usual_usd`.

| Field | What it takes |
| --- | --- |
| `brief` | Required. The whole script as it is written: headings, action, dialogue. Up to 64,000 characters, an emoji counting two. What the script leaves unsaid can stand here too, in your own words: the language of the voices, captions, the music, an end card. |
| `seconds` | How long the film runs, 15 to 2400. It is 30 when left out, whatever the script says. |
| `aspect_ratio` | `16:9` when left out, `9:16`, `21:9`, `4:3`, `3:4` or `1:1`. |
| `resolution` | `1080p` when left out, or `720p`, each at its own price. `21:9` is made at 1080p only. |
| `max_price_usd` | `0`: the film waits at its script until you approve it. A figure: at or under it the film is made without asking, above it the film waits. Left out: it is made at its price. A film past 15 minutes always waits. |
| `references` | What the film should work from, up to 70: a face, a place, a product, a recording, a document. Each is an address, or `{ "url", "person", "note" }`. `person` says who a picture shows or whose voice a recording is, and `note` how you mean it. |
| `continues` | The `film_…` id of the film this one goes on from: the same people, places, look and sound. |
| `metadata` | An object of your own, up to 2,048 bytes, given back on the film. |
| `webhook_url` | An `https://` address of yours that is told when the film moves. |

- **There is no `script` field.** The script goes in `brief`. A field the API does not know is refused, and nothing is made.
- **Send an `Idempotency-Key` with each film.** The same key with the same body gives back the same film, so a call sent twice is one film.
- **A script longer than 64,000 characters, or one in a PDF or Word file,** goes in `references` as a document. Say in `brief` that it is to be filmed as written, and in which language.
- **Five scripts wait for a yes at a time,** counted over a day and over the whole account. A sixth film waits at `queued` with `held`, and once five are written and unanswered a new one answers `429 script_limit`. An approval makes room at once.

## Characters and dialogue

- **They speak on screen,** each in a voice of their own. In the script you read first, a shot's `speaker` and `words` say who speaks and what. A narrator is a speaker too.
- **They stay the same.** Each main character's look is settled in pictures first, and every shot they are in is made from those pictures. They come with the script, in `script.pictures`. The next episode starts from the same ones.
- **A look of your own is a picture.** Upload it once and use its id in as many films as you like. It is kept for seven days from its last use:

  ```bash
  curl https://loopling.ai/v1/files \
    -H "Authorization: Bearer $LOOPLING_API_KEY" \
    -F file=@ruth.jpg
  ```

  In the film's `references` it is `{ "url": "file_…", "person": "Ruth" }`. A public `https://` address works in place of the id.
- **A narration or a song of your own** goes in `references` too. Say which it is in its `note`, and the film uses the recording as it is.

## Read the script and the price

```bash
curl https://loopling.ai/v1/films/$FILM \
  -H "Authorization: Bearer $LOOPLING_API_KEY"
```

Once `status` is `awaiting_approval`, everything there is to read before you pay is on the film:

| On the film | What it holds |
| --- | --- |
| `price` | `usd`, the exact price, and `reason`, the sum in words. It stands until `expires_at`, seven days. |
| `script.version` | The version you are reading. Your yes names it. |
| `script.shots[]` | Each shot: `n`, `seconds` and `picture`, what is seen. Where somebody speaks, `speaker` and `words`. `people` says who is in it. |
| `script.sound` | `music`, `voice` and `effects`, in words. |
| `script.title`, `script.idea`, `script.look` | The film in short. |
| `script.pictures[]` | The people, things and places the studio drew with the script. Each `url` opens without a sign-in, so you can show it to your customer. |
| `assumptions[]` | What the studio decided where your script left it open. |
| `materials[]` | What became of each thing you sent. |

One film at that point, shortened:

<!-- prices:start json seconds=60 resolution=1080p -->
```json
{
  "id": "film_3f7a91c2d8e04b65a1f0c97e2b5d6a48",
  "status": "awaiting_approval",
  "seconds": 60,
  "aspect_ratio": "9:16",
  "resolution": "1080p",
  "price": { "usd": 27, "reason": "60 seconds at $0.45 a second." },
  "script": {
    "version": 1,
    "title": "Half a Loaf",
    "sound": { "music": "A small waltz on an old piano", "voice": "Tom and Ruth, close and quiet", "effects": "Coins on wood, a stool, a clock" },
    "shots": [
      { "n": 1, "seconds": 6, "picture": "One round loaf on a bare shelf. The clock above it says ten to six.", "people": [] },
      { "n": 2, "seconds": 5, "picture": "Tom, his schoolbag on both shoulders, looks up at the loaf.", "people": ["Tom"], "speaker": "Tom", "words": "Is that one taken?" }
    ]
  },
  "awaiting_approval": { "reason": "over_ceiling" }
}
```
<!-- prices:end -->

## Approve, or turn it down

The yes names the version that was read. If the script has changed since, the call answers `409 script_version_stale`, and nothing is held.

```bash
curl https://loopling.ai/v1/films/$FILM/approve \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: episode-1-approve" \
  -d '{"script_version": 1}'
```

The no is a cancel. With `max_charge_usd` at `0` it can never cost anything: if there were something to pay, the call would answer `409 cancel_charge_moved` and cancel nothing.

```bash
curl https://loopling.ai/v1/films/$FILM/cancel \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"max_charge_usd": 0}'
```

**Past 15 minutes** a film is made in acts. Your yes pays for all of it. When every act is made the film waits once more, with the reason `acts_ready`: approve again with the body `{}`, and the acts are joined.

## The states of a film

| `status` | What it means | What you do |
| --- | --- | --- |
| `queued` | It waits for the studio or, with `held`, behind five scripts of yours not yet approved. | Nothing, or answer those |
| `scripting` | The studio is writing the script and pricing it. | Nothing |
| `awaiting_approval` | Something waits for you. `awaiting_approval.reason` says what, and `message` which call answers it. | Approve, ask for a change, or cancel |
| `making` | The price is held and the film is being made. `making` says where each shot stands. | Nothing, or show `making.watch_url` to your customer |
| `delivered` | It is finished, and `video.url` is the MP4. | Download it |
| `failed` | It ended without a film, and nothing was charged. `error` says why. | Read `error.message` |
| `cancelled` | You cancelled it, or its price was not approved within seven days. | Nothing |

`making.watch_url` is a page where your customer watches the film being made, shot by shot, and then the film. It carries no price. A film past 15 minutes has none, and says where each act stands in `acts`.

| `awaiting_approval.reason` | Why it waits |
| --- | --- |
| `over_ceiling` | The price is above your `max_price_usd`. With `0` it always is. |
| `insufficient_balance` | The balance, or the key's own limit, does not cover the price. Nothing is held: add funds, then approve. |
| `script_ready` | The film is past 15 minutes, or the script left out some notes of your last change: its `left_out` says which. |
| `change_not_applied` | The script does not have your last change. Send it again, or approve this version by its number. |
| `acts_ready` | Every act is made. Approve joins them. |

## Webhooks

Name a `webhook_url` when you send the script, and you need not poll. (Without one, read the film once a minute.) Each event is a signed `POST` with `type`, `created_at` and `data`, the film as `GET /v1/films/{id}` returns it at that moment.

| `type` | Sent when |
| --- | --- |
| `film.awaiting_approval` | A script and its price wait for your yes, or a change's price does, or the acts wait to be joined. |
| `film.started` | The price is held, and the film is being made. |
| `film.first_shot` | The first shot is there. |
| `film.delayed` | The film comes later than was said: `data.making.ready_at` is the new time. |
| `film.delivered` | The film is finished, and again when a change to it is. |
| `film.failed` | It ended without a film. |
| `film.cancelled` | It was cancelled, or its price lapsed. |
| `film.exported` | The files you asked for out of a finished film are ready. Here `data` is that request, not the film. |

Check the signature on the raw bytes, before you parse them. The secret is on [API keys](https://loopling.ai/developers/keys).

```python
import base64, hashlib, hmac, time

def verify_webhook(raw_body: bytes, headers, secret: str) -> bool:
    msg_id, timestamp = headers["webhook-id"], headers["webhook-timestamp"]
    key = base64.b64decode(secret[len("whsec_"):])
    expected = hmac.new(key, f"{msg_id}.{timestamp}.".encode() + raw_body, hashlib.sha256).digest()
    given = [each[3:].encode() for each in headers["webhook-signature"].split() if each.startswith("v1,")]
    fresh = abs(time.time() - int(timestamp)) <= 300
    return fresh and any(hmac.compare_digest(base64.b64encode(expected), each) for each in given)
```

Answer `2xx` within 10 seconds and do the slow work afterwards. Any other answer is tried again, seven times in all, under the same `webhook-id`: skip an id you have handled. Answer `2xx` to a type you do not know. A long film may be sent without its longest fields, marked `truncated: true`: read it for the rest. The same in Node: [webhooks](https://loopling.ai/developers/docs/webhooks#sec-verify).

## Take the film

```bash
curl -L -o film.mp4 https://loopling.ai/v1/films/$FILM/content \
  -H "Authorization: Bearer $LOOPLING_API_KEY"
```

The address answers with a redirect to a link on another host, signed for an hour. Do not send your key on to it.

- **The dialogue, checked.** `lines` compares each spoken line of the film with the script you approved. To accept a film automatically, look for `lines.checked` being `true` and `lines.not_as_written` being empty.
- **Each shot as a file.** On a film up to 5 minutes, `footage` holds every shot as an MP4 of its own, and one ZIP of them all, to cut in your own editor.
- **A vertical cut, a clip or a still.** `POST /v1/films/{id}/exports` takes them out of the finished film, at no extra charge: [files from a finished film](https://loopling.ai/developers/docs/films#sec-exports).

## Ask for a change

**On the script**, before you approve it. Send notes in your own words, one or a list. The studio writes a new version, and the price stays the same.

```bash
curl https://loopling.ai/v1/films/$FILM/changes \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: episode-1-change-1" \
  -d '{"notes": ["The clock hangs over the door.", "Tom is alone in the last shot."]}'
```

The film goes back to `scripting`, then waits again. The last entry in `changes` says what became of your notes: `applied`, with the `script_version` that has them and any it `left_out`; `refused`, with the reason in `error`; or `kept_for_film`, when the studio takes them along as the film starts.

**On the finished film**, the same call, until 30 days after its latest cut:

```bash
curl https://loopling.ai/v1/films/$FILM/changes \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: episode-1-change-2" \
  -d '{"notes": ["The music a little lower under the dialogue.", "Shot 2 again, with Tom closer to the counter."], "max_price_usd": 0}'
```

- **What needs no new footage** is made at once and costs nothing: `free_notes`.
- **What does** is `new_footage`, with its `seconds` and its `price_usd`. With `"max_price_usd": 0` it waits, and `awaiting_approval` stands on the film with that change's id. Approve with the body `{}`, or turn it down with the cancel above, at no charge.
- **You can answer at once.** A yes or a no said while the `free_notes` are being made is kept until their cut is delivered. After a yes, the new footage comes as the film's next cut.
- **Without `max_price_usd`**, the new footage is held from your balance and made at once.
- **One change at a time.** While one is being made, another answers `409 change_at_work`.
- **On a film made in acts**, name the act: `"act": 3`.

A finished film goes back to `making` until its new cut is delivered. `film.delivered` is then sent again, and `video.url` serves the new cut.

## The next episode

Send the next script with `continues`. The studio is handed the film before, its people, places, look and sound, and keeps to them.

```bash
curl https://loopling.ai/v1/films \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Idempotency-Key: episode-2" \
  -F "brief=<my-next-script.fountain" \
  -F seconds=60 \
  -F aspect_ratio=9:16 \
  -F resolution=1080p \
  -F max_price_usd=0 \
  -F continues=$FILM
```

- **When:** as soon as the film before is approved. Until then the call answers `409 film_not_settled`.
- **What it does not take over:** the length, the frame and the size. Send them each time.
- **Which one:** the last episode of the story. That one brings the ones before it.
- **An episode between two:** `continues` is the one before, and the one after goes in `references` by its `film_…` id, with a note that says so.
- **What it took over** is in `took_over`, once the studio has started.

## When a call is refused

Every refusal has one shape, `{ "error": { "type", "code", "message", "request_id" } }`. Branch on `code`. Nothing is made or charged by a refused call.

| HTTP | `code` | What to do |
| --- | --- | --- |
| 400 | `too_long` | The script is over 64,000 characters: divide it, or send it as a document in `references`. |
| 400 | `unsupported_parameter` | `message` lists the fields the call takes. |
| 402 | `insufficient_ink` | The balance does not cover the price: `message` says both figures. Add funds, then send the call again. |
| 402 | `key_ink_limit_reached` | Raise the key's own limit. |
| 409 | `script_version_stale` | Read the film again, then approve the version that stands. |
| 409 | `not_awaiting_approval` | Nothing waits: read where the film is. |
| 409 | `idempotency_conflict` | This key belongs to another request. |
| 409 | `film_not_settled` | The film in `continues` has no approved script yet. |
| 429 | `script_limit` | Five scripts of the past day are written and not approved. `Retry-After` says when there is room. |

No answer at all? Send the same call again with the same `Idempotency-Key`. It is done once.

## Try it without a key

`python3 tests/stand_in.py`, in this repository, answers these calls on your own computer: refusals, lost answers and failed films included. Nothing is ordered, filmed or charged. It prints the address and the key to use, and any language can call it.
