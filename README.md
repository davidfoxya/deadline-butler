# Deadline Butler ⏰

A personal agent that lives on a [Fly.io Sprite](https://fly.io/hackmas/)
and remembers every expiring free credit, hackathon deadline, and
subscription trial so I don't have to.

Built during **Fly.io Hack-mas 2026**.

## How it works

- **Lives on a Sprite** — the deadline list sits on the Sprite's
  persistent disk. The Sprite sleeps between checks (near-zero cost)
  and wakes with its memory intact.
- **Uses a Sprites connector** — reminders are filed as GitHub issues
  through the GitHub connector gateway. The GitHub token never enters
  the Sprite, so code the agent runs can't leak it.
- **Tiny web UI** — live countdown cards, urgent items highlighted.

## Run it

```sh
python3 butler.py check                 # what expires within 48h?
python3 butler.py list                  # everything, sorted
python3 butler.py add "Thing" 2027-01-02T16:00:00+08:00 "note"
python3 butler.py remind owner/repo     # file a GitHub issue via connector
python3 butler.py serve 8080            # web UI
```

Pure Python standard library. No dependencies, no API key in the sandbox.
