# Voice Guide — site handoff (Team No Idea · Hack Apertus Basel)

Open `Voice Guide.dc.html` in a browser (serve the folder: `python3 -m http.server`, then http://localhost:8000/Voice%20Guide.dc.html).

## Pages
00 Voice Guide · 01 Problem · 02 Phone App · 03 Extension · 04 Agents · 05 Knowledge · 06 Console · 07 Criteria · 08 Sovereignty · 09 Business

## Shared components
- Site Nav / Site Footer — tab bar + prev/next (prop `active` = page index)
- Explainer — canvas animation per page (prop `kind`)
- ios-frame.jsx, browser-window.jsx — device/browser chrome
- support.js — runtime for .dc.html files (keep next to the pages)

## Backend hooks (set the `apiBase` prop on the page)
- 06 Console: GET /api/calls, /api/calls/{id}, /api/handovers; POST /api/handover/{id}/take|reply|release (existing server.py routes)
- 05 Knowledge: GET /api/kb/graph → {nodes:[{id,label,kind,detail}], edges:[{source,target,label}]} (kinds: question, concept, fact, bag, css, task, rule) — new endpoint to build

## Data note
All page data is demo data from the repo. 09 Business: only CSS customer counts (annual report 2025) are real; other inputs are assumptions.
