# CSS Begleiter: live form guide (browser extension)

Spotlights one form field at a time on the real page and explains it in plain words, in the caller's language.
Apertus plans the steps from whatever fields the page shows (no per-site rules); code enforces the privacy rules:
identity fields are never read or suggested, suggestions only come from what the caller said in the chat,
and the customer always presses send.

Install: chrome://extensions → Developer mode → Load unpacked → this folder. Set the server in the popup.
From the /app chat, the "Zum Formular" link carries `#cssassist=<session>`, so the guide knows what was already said.
