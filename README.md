# Script to film: your script in, a finished film out

Script to movie by API: loopling's script to film AI takes your whole script in one call and gives back one MP4, with every shot, the actors' dialogue in their own voices, the music, the sound and the edit, for <!-- prices:start rates -->$0.30 a second at 720p, $0.45 at 1080p<!-- prices:end -->. Character dialogue and an original score are part of that call and of its price. Before you pay, the API shows you each line with who says it, the music, and the exact price. The film model is loopling 1.1.

## With your agent

```bash
npx skills add loopling-ai/script-to-film
```

Claude Code, Codex, Cursor or any agent that takes skills can then do it from your folder. Say: *Make a film from my-script.fountain, 90 seconds, vertical.* The skill has it say the price at both sizes, show you the studio's script, and stop there for your yes.

The agent needs your key in `LOOPLING_API_KEY`. A key needs one top-up, from $10.

No key? Add [loopling's MCP server](https://github.com/loopling-ai/video-generation-mcp) to Claude, Claude Code, Codex or Cursor, sign in, and paste your script in the chat. A film made there runs to 15 minutes. Step by step: [Can Claude make a movie?](https://loopling.ai/guides/claude-ai-movie-maker-mcp)

## With the API

```bash
# 1. Send the script. With 0 the film waits for your yes, and nothing is charged.
curl https://loopling.ai/v1/films \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: half-a-loaf-1" \
  -d '{
    "brief": "INT. CORNER BAKERY - EVENING\n\nClosing time. One round loaf is left on the shelf. TOM, nine, counts his coins onto the counter.\n\nTOM\nI only have half.\n\nRUTH, the baker, climbs a stool and pushes the big hand of the clock past six.\n\nRUTH\nAfter six it is half price.",
    "seconds": 30,
    "resolution": "1080p",
    "max_price_usd": 0
  }'

# 2. Read the script and the price. FILM is the id in the first answer.
curl https://loopling.ai/v1/films/$FILM \
  -H "Authorization: Bearer $LOOPLING_API_KEY"

# 3. Say yes to the version you read. The film is made, and charged when it is delivered.
curl https://loopling.ai/v1/films/$FILM/approve \
  -H "Authorization: Bearer $LOOPLING_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"script_version": 1}'
```

The second call answers like this once the script is written, shortened here:

<!-- prices:start json seconds=30 resolution=1080p -->
```json
{
  "id": "film_3f7a91c2d8e04b65a1f0c97e2b5d6a48",
  "status": "awaiting_approval",
  "price": { "usd": 13.5, "reason": "30 seconds at $0.45 a second." },
  "script": {
    "version": 1,
    "title": "Half a Loaf",
    "sound": { "music": "A small waltz on an old piano", "voice": "Tom and Ruth, close and quiet", "effects": "Coins on wood, a stool, a clock" },
    "shots": [
      { "n": 1, "seconds": 13, "picture": "Tom counts his coins onto the counter and looks up at the last loaf.", "speaker": "Tom", "words": "I only have half." },
      { "n": 2, "seconds": 17, "picture": "Ruth, up on the stool, pushes the big hand of the clock past six.", "speaker": "Ruth", "words": "After six it is half price." }
    ]
  }
}
```
<!-- prices:end -->

After the yes, read the film until its `status` is `delivered`. `video.url` is then the MP4, and opens with your key. This film costs <!-- prices:start film seconds=30 -->$9 at 720p or $13.50 at 1080p<!-- prices:end -->, as `resolution` says.

[Every field, webhooks and changes](docs/script-to-film-api.md) · [Get a key](https://loopling.ai/developers/keys) · [Films made with loopling](https://loopling.ai/community)

## With Python

The same tool the agent uses, from your terminal. Python 3.9 or newer, and one package.

```bash
git clone https://github.com/loopling-ai/script-to-film
cd script-to-film
python3 -m pip install requests
export LOOPLING_API_KEY="lpl_…"

python3 script_to_film.py my-script.fountain --seconds 90 --aspect 9:16
```

1. It says how long your text is, and what the film costs at 720p and at 1080p.
2. It sends the text whole. The studio writes its shooting script, and nothing is charged.
3. It shows you that script and the exact price, and waits for you to type yes or no.
4. After a yes the film is made, and saved as `my-script.mp4`. After a no nothing is charged.

| Add | For |
| --- | --- |
| `--seconds 90` | The length. Left out, it suggests one from your text and asks. |
| `--aspect 9:16` | The frame: `16:9` when left out, `9:16`, `21:9`, `4:3`, `3:4` or `1:1`. |
| `--resolution 720p` | The size, `720p` or `1080p`. Left out, it asks. |
| `--quote` | Stop at the script and its price. |
| `--resume film_…` | Pick a film up again, wherever it stands. |
| `--character "Ruth=ruth.jpg"` | What somebody in your script looks like. Again for each one. |
| `--picture shop.jpg` | A product or a place the film should show. |
| `--continues film_…` | The next episode of that film. |
| `--text` | Show the text as it would be sent, and order nothing. |

`--help` shows the rest. A cut connection never orders or pays twice: the same command, run again, goes on with the same film. With [uv](https://docs.astral.sh/uv/), `uv run script_to_film.py my-script.fountain` brings the package by itself.

No script at hand? `examples/half-a-loaf.fountain` is one. To see all of it with nothing ordered, run `python3 tests/stand_in.py`: a stand-in for the API, on your own computer.

## What it costs

<!-- prices:start table seconds=15,30,60,90,180,300,600 -->
| Finished film | 720p | 1080p |
| --- | ---: | ---: |
| 15 seconds | $4.50 | $6.75 |
| 30 seconds | $9 | $13.50 |
| 60 seconds | $18 | $27 |
| 90 seconds | $27 | $40.50 |
| 3 minutes | $54 | $81 |
| 5 minutes | $90 | $135 |
| 10 minutes | $180 | $270 |

US dollars for the finished film: $0.30 a second at 720p, $0.45 at 1080p. From [loopling.ai/pricing](https://loopling.ai/pricing), read on December 26, 2026.
<!-- prices:end -->

- The studio's script costs nothing. Neither does a film that fails.
- The length and the size set the price, never the number of shots, voices or characters.
- The price you approve is the price of the film. It is held at your yes, and charged when the film is delivered.
- Larger top-ups lower it: [volume pricing](https://loopling.ai/developers/docs/films#sec-volume).

## What you read before you pay

- Every shot: how long it is, what is seen, who speaks, and the words they say.
- The look, the music, the voices and the sound effects.
- Pictures of your characters, places and things, drawn with the script.
- What the studio decided where your script left it open.
- The exact price.

Notes on the script cost nothing: [ask for a change](docs/script-to-film-api.md#ask-for-a-change), and the studio writes a new version. A script waits seven days for your answer. Then it lapses, and nothing is charged.

## The next episode

```bash
python3 script_to_film.py examples/half-a-loaf.fountain --seconds 60 --aspect 9:16
python3 script_to_film.py examples/the-early-shift.fountain --seconds 60 --aspect 9:16 --continues film_…
```

`--continues` hands the studio the film before: its people, places, look and sound. Once you have said yes to one episode, you can send the next. Each is a film of its own, at its own price.

## Which files it reads

| File | What is sent |
| --- | --- |
| `.fountain`, `.txt`, `.md` | The text as it stands, in UTF-8 or UTF-16. |
| `.fdx`, Final Draft | The title page and the script, as on its pages. Script notes, headers and omitted scenes stay out. |
| `.docx`, Word | Paragraphs, tables and text boxes. Comments, footnotes, headers and text you deleted stay out. |

Nothing is rewritten or cut. One film takes up to 64,000 characters. A longer script goes in parts, each with `--continues`. From a PDF, export one of these first.

## Questions

### Can AI turn a script into a movie?

Yes. Send the whole screenplay, dialogue included. loopling 1.1 makes every shot, gives the actors their voices, writes the music, adds the sound and edits it all into one MP4. You read its shooting script and the exact price first.

### Is there an API that turns a script into a finished film with voices and music?

Yes: `POST https://loopling.ai/v1/films`, with your script in `brief`. The dialogue, the voice-over, the music, the sound effects and the edit come with that call. There is nothing to add and nothing to stitch. [Every field that matters for a script](docs/script-to-film-api.md).

### Do the characters speak?

Yes, on screen, each in a voice of their own. The shooting script you read first shows each line and who says it. Every cut is listened to before it is delivered, and each spoken line is compared with that script.

### Do the characters stay the same through the whole film?

Yes. Each main character's look is settled in pictures first, and every shot they are in is made from those pictures. The next episode starts from the same ones. To decide a look yourself, send a picture: `--character "Ruth=ruth.jpg"`.

### How long can the film be?

15 seconds to 40 minutes, by API. Past 15 minutes the film is made in acts. You approve twice: once for the price, then once to join the acts, which charges nothing more. The tool here sends the second one for you.

### What does a script to movie AI cost?

Here, <!-- prices:start rates -->$0.30 a second at 720p, $0.45 at 1080p<!-- prices:end -->. A one-minute film is <!-- prices:start film seconds=60 -->$18 at 720p or $27 at 1080p<!-- prices:end -->, with its voices, music and edit. There is no subscription. [Every length](#what-it-costs). By the pages of a screenplay: [AI short film maker](https://loopling.ai/guides/ai-short-film-generator).

### Do I keep the rights?

Yes. For the app and the API the [Terms](https://loopling.ai/legal/terms) say: "Your work is yours. We never train AI on it or sell it, and we make it public only if you share it; AI providers handle what we send them under their own terms." The film is for commercial use and has no watermark ([pricing](https://loopling.ai/pricing)). Send only what you hold the rights to, and a real person's face, voice or name only with their consent. Parts made by AI alone may have no copyright where you live.

### Can I change the film?

Yes, until 30 days after its latest cut. The voice-over and its words, the captions, the music, the colours and the edit are free to change, as often as you like. New footage and footage made again are priced by their seconds, at the film's own rate, and you can see that price before you say yes to it. [How to ask](docs/script-to-film-api.md#ask-for-a-change).

### Is it a video model or a film model?

A film model. A video model makes one clip from one prompt, and the script, the voices, the music and the edit stay with you. loopling 1.1 makes the whole film.

### Can I do it in the browser?

Yes: paste your script in the [Playground](https://loopling.ai/studio-1/playground).

---

loopling is an independent API provider. It is not affiliated with the makers of the models it uses, nor with Anthropic, OpenAI or Google. The code here is [MIT](LICENSE), and the two sample scripts are ours: use them as you like.
