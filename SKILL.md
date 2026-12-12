---
name: plain-writing
description: Write in plain, controlled English and check the draft with a deterministic checker. Use when the user asks to write clearly, in plain language or Simple English, for a general audience, or to check/edit text for readability, jargon, passive voice, or overly long sentences.
when_to_use: "Write this in plain English", "make this easier to read", "check my draft", "simple words", "avoid jargon", writing documentation, guides, or public-facing text where clarity matters more than style.
allowed-tools: Read Write Edit Bash(*check.sh*)
license: MIT (code); word-list data is CC BY-SA 4.0 — see NOTICE
compatibility: Python 3.11+; spaCy with en_core_web_sm for full checks (scripts/setup.sh, one time). Works in reduced stdlib mode without it.
---

# Plain writing

Write short, clear text in a controlled vocabulary, then prove it with the
checker script in this skill. Do not claim the text is plain or simple
until the checker passes.

## Workflow

1. **Identify the audience and profile.** Use the project's
   `.writing-skill.toml` if present, else the defaults (profile
   `general`: tier 1 + tier 2, the 5,000-lemma corpus-built
   vocabulary). Use `core` (tier 1 only, 3,000 lemmas) for strict
   mode.
   If the text is instructions, keep each sentence to one action.

2. **Draft in the controlled style from the start:**
   - Short sentences. Hard limit 25 words; aim for 20 or fewer.
     Long procedural sentences must be split — the checker treats a
     21–25-word imperative (base-form root verb, no subject) as an error.
   - Active voice. Name who acts. Address the reader as "you".
   - Simple present tense. One idea per sentence, one instruction
     per sentence. Use lists for steps, not long sentences.
   - Common words. Prefer short, everyday words (the checker flags
     jargon pairs like *utilize* → *use*).
   - Spell out every acronym on first use: "Central Processing Unit (CPU)".
   - Use the same word for the same thing every time. Do not swap in
     synonyms for variety.
   - Cut filler (*just, simply, very*) and long words where a short
     word means the same.

3. **Write the draft to a file, then run the checker** with the full
   path to this skill's script (`<skill-directory>/scripts/check.sh
   path/to/draft.md`). The wrapper picks the skill's `.venv`
   automatically; `--format text` gives a human-readable report, JSON
   is the default for machine use.

4. **Fix every error and re-run.** Repeat at most three times. After
   three rounds, stop and show the user what remains unresolved.
   Fix warnings when the fix costs nothing; otherwise leave one
   short note about them. Do not paste raw JSON at the user.

5. **Out-of-vocabulary technical terms and proper names:** do not
   contort the sentence around them and do not silently accept them.
   Ask the user to choose: rewrite with a common word, add the term to
   their personal allowlist (`~/.config/writing-skill/allowlist.txt`),
   add it to the project allowlist (`.writing-skill/allowlist.txt` in
   the repo being written about), or allow it once. Only write to an
   allowlist after the user picks it. Never edit the bundled word lists
   in `data/` — they are shared source data, not user vocabulary.

6. **Report the result plainly:** what was checked, errors fixed,
   anything left, and the Flesch–Kincaid grade from the checker summary.

## Checker exit codes and setup

- `0` — no errors (warnings may remain).
- `1` — errors found; fix and re-run.
- `2` — configuration error; read the message and fix the TOML file.

If the checker summary says `mode: fallback`, spaCy is not set up:
part-of-speech, passive-voice, and procedural-sentence checks are
reduced. Ask the user to run `scripts/setup.sh` once in the skill
directory (creates `.venv/`, installs spaCy, downloads the
`en_core_web_sm` model). Until then, keep drafting and checking in
fallback mode rather than blocking the work.

## What the checker enforces

Configured per rule (`error` / `warn` / `off`) in `writing-skill.toml`;
defaults: out-of-vocabulary and wrong-part-of-speech are errors,
sentence length over 25 words is an error, passive voice / jargon /
unexplained acronyms / long words / filler / proper names warn once
each, and Flesch–Kincaid grade is reported with a warning above the
target grade. See README.md for the full rule list and config format.
