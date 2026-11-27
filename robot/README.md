# Gazette Robot (Step 1 — ₹0 test)

`gazette_robot.py` — one run does one full check of the official site:
1. Reads the newest 20 Gazettes from egazette.bihar.gov.in (Gazette.aspx).
2. Any PDF file name not in `state.json` is NEW.
3. Downloads the PDF (GazettePublished/<file>), extracts text with pdftotext.
4. Sends the text to the Gemini API for the Hindi + English summary
   (the prompt inside the script explains Kruti Dev decoding and the
   "never invent an in-force date" rule).
5. Adds the entry to `../data/site_data_v2.json` and marks it known.

## The key
The Gemini API key is read ONLY from the environment variable
`GEMINI_API_KEY`. It is never written into any file.
Without a key the robot runs in dry-run mode: it saves the extracted text
and the exact prompt into `pending/` and stops before the summary step.

Run: `GEMINI_API_KEY=... python3 gazette_robot.py`
Dry run: `python3 gazette_robot.py --dry-run`

## Daily plan (Sat's rule, 27 Nov 2026)
- NEW Gazettes first (best model), then the archive newest -> oldest.
- Free limits are per model per day; the robot counts its own usage in
  `state.json` (MODEL_LIMITS in the script) and stops for the day instead
  of wasting requests. ~1,250 summaries/day across the 3 free models
  => the 20,896-Gazette archive takes roughly 17 days.
- Checking the site costs nothing; the key is used only when a summary
  is actually made.

## Later
- Run every 2 minutes via cron on the server (Oracle Always Free first
  choice; the script is plain Python 3 stdlib + pdftotext, so it runs
  anywhere).
- Archive paging (Gazette.aspx postback pager) is a separate addition
  for Step 2.
