# Blind dialect listening test

Listeners hear 10 clips (random order per listener) and guess the Swiss German region. `/results` compares guesses with the truth and a model.

## Run
```sh
cd speech/eval/listening
../../../.venv/bin/python make_set.py     # once: builds audio/ + manifest.json (seed 42)
../../../.venv/bin/python server.py       # http://localhost:8099/  (also on LAN, URL printed)
```
Results: http://localhost:8099/results

## Reset answers
`rm answers.json` (the server recreates it).

## Files
- `manifest.json`: `{"clips": [{clip_id, file, source, original_path, true_region, speaker_id, sentence}], "exclude_asgdts_speakers": [client_ids]}`
- `answers.json`: list of `{name, clip_id, guess, confidence ("sure"|"unsure"), timestamp}`; same name+clip overwrites.
- `predictions.json` (you create it): `{"clip01": {"pred": "Basel", "conf": 0.87}, ...}`; until present the model column shows "pending".
- `audio/` and `answers.json` are git-ignored. `/api/clips` never exposes true dialect.

Majority vote: ties and "Weiss nicht" votes count as not-correct (don't-know votes are not counted in the vote).
