---
name: script-to-film
description: Turn a script or screenplay file into a finished film, one MP4 with every shot, the actors' voices, the music, the sound and the edit. Use when someone wants a script or a screenplay made into a movie, a film, a short film, an episode or a video, from a .fountain, .fdx (Final Draft), .docx, .txt or .md file, or wants the next episode with the same characters. Say the price at 720p and at 1080p, show the studio's shooting script, and make nothing before the person's yes.
license: MIT
compatibility: Python 3.9 or newer with the requests package (or uv, which brings it), internet access, and a loopling API key in LOOPLING_API_KEY.
---

# Script to film

`script_to_film.py`, beside this file, sends a script to the loopling Studio API and brings the finished film back as one MP4. Run it from the person's own folder, by its full path; below it is written as `script_to_film.py`. With uv, `uv run script_to_film.py …` brings the one package it needs.

The script is theirs. Send the file as it is: do not rewrite it, shorten it or add to it.

## 1. Say the price at both sizes

```bash
python3 script_to_film.py my-script.fountain --aspect 9:16 < /dev/null
```

This orders nothing and needs no key: it ends at a question that nobody answers. It says how long the text is, how long such a text usually reads, and what a film of that length costs at 720p and at 1080p. Give the person both prices. With `--seconds 90` they are the prices of 90 seconds.

Then ask, in one message, for whatever they have not said yet:

- **The length**, 15 seconds to 40 minutes. What the tool says is a suggestion.
- **The frame**: `16:9`, `9:16`, `21:9`, `4:3`, `3:4` or `1:1`.
- **The size**, `720p` or `1080p`, each at its own price.

## 2. Get the studio's script

```bash
python3 script_to_film.py my-script.fountain --seconds 90 --aspect 9:16 --resolution 1080p --quote
```

The studio writes its shooting script, and nothing is charged. Run it in the background: it returns when the script is written, and prints the price at both sizes, the script, the exact price and the commands that go on from there.

Show the person the whole script, every shot and every line, its exact price, and what the other size would cost. Then stop until they answer. Asking for a film is not yet a yes to its price.

## 3. Do what they answer

- **Yes:** run the command it printed, with the version they read. The price is held, and charged when the film is delivered. Run it in the background: it returns when the MP4 is saved. Early on it prints a link where the film can be watched while it is made: pass it on.

  ```bash
  python3 script_to_film.py --resume film_… --approve 1 --out my-script.mp4
  ```

- **No:** `python3 script_to_film.py --resume film_… --cancel`. Nothing is charged.
- **Another length, frame or size:** that is another film. Turn this one down with `--cancel`, and do step 2 again.
- **Something in the script should be different:** send it in their own words, which costs nothing. Then `--resume film_… --quote --out my-script.mp4` shows the new version, and says whether the note is in it. Tell them what changed, and ask again.

  ```bash
  curl https://loopling.ai/v1/films/film_…/changes \
    -H "Authorization: Bearer $LOOPLING_API_KEY" \
    -H "Content-Type: application/json" \
    -H "Idempotency-Key: a-new-one-for-each-change" \
    -d '{"notes": ["Tom is alone in the last shot."], "max_price_usd": 0}'
  ```

## 4. Hand it over

Say where the MP4 is, what was charged, and what the tool says of the spoken lines.

A change to the finished film goes by the same call as above, until 30 days after the latest cut. The voice-over and its words, the captions, the music, the colours and the edit are free to change, and are made at once. New footage and footage made again have a price. With `"max_price_usd": 0` in the call that part waits, and its price is `new_footage.price_usd` in the last entry of `changes`. Say it, and stop until they answer.

- **Yes to that price:**

  ```bash
  curl https://loopling.ai/v1/films/film_…/approve \
    -H "Authorization: Bearer $LOOPLING_API_KEY" \
    -H "Content-Type: application/json" \
    -H "Idempotency-Key: a-new-one-for-each-yes" \
    -d '{}'
  ```

- **No:** `--resume film_… --cancel`. Nothing is charged, and what was free is made all the same.

Then `--resume film_… --out my-script.mp4`, in the background, saves the new cut beside the first. The charge it prints is the whole film's, its changes included.

## More

- **The next episode:** add `--continues film_…`, the film before it, to the command of step 2. It keeps that film's people, places, look and sound. It can be sent once that film is approved.
- **What somebody looks like:** `--character "Ruth=ruth.jpg"`, again for each one. A product or a place: `--picture shop.jpg`. Before a picture leaves their computer, say which one and ask.
- **Cut off?** Run the same command again. It goes on with the same film, and nothing is ordered or charged twice.
- **Stopping a film after the yes:** `--resume film_… --cancel` stops it while no shot is filmed. After that it stops nothing, and says what the seconds filmed so far cost. With a yes to that figure, send `POST /v1/films/film_…/cancel` with it as `max_charge_usd`.
- **A text over 64,000 characters** is refused, never cut. Ask the person where it divides, and make each part a film that goes on from the one before.
- **A PDF** is not read. Ask for the script as one of the files above.
- **The key** is in `LOOPLING_API_KEY`. Never print it and never write it to a file. Without one, send the person to https://loopling.ai/developers/keys: a key needs one top-up, from $10.

Every field of the API behind it: https://github.com/loopling-ai/script-to-film/blob/main/docs/script-to-film-api.md
