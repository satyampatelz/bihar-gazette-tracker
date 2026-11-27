# Sat ke liye — Roz Robot Kaise Chalana Hai

## Sabse aasan tareeka — RUN.bat (roz bas yehi karna hai)

Repo wale folder me **RUN.bat** naam ki file hai — us par **double-click** kar do. Wo khud:
1. GitHub se naya code kheech legi (git pull)
2. Dono program ki **do window khol degi** — dono ko khula chhod do, band mat karna

Bas itna hi. Neeche wale lambe step sirf tab ke liye hai jab RUN.bat kabhi kaam na kare.

---

**Do program hai, do window me chalte hai:**
1. **Pehla (refresh wala)** — `robot_loop.py` — har 2 minute naya Gazette dekhta hai
2. **Dusra (purane wala)** — `archive_loop.py` — purane Gazette ek-ek karke add karta hai

## Har baar laptop kholne pe ye karo

**Step 1.** Ek **cmd** window kholo (Start dabao, `cmd` likho, Enter)

**Step 2.** Ye lambi line poori copy karke chalao (robot wale folder me jaane ke liye):
```
cd C:\Users\sp385\Downloads\bihar-gazette-tracker-main\bihar-gazette-tracker-main\bihar-gazette-tracker\robot
```

**Step 3.** Hamesha pehle ye chalao (GitHub se naya code/fix lene ke liye):
```
git pull
```
`Already up to date` aaye to sab theek hai.

**Step 4.** Isi window me **pehla program** chalao:
```
python robot_loop.py
```
Window me har 2 minute line aati rahegi — matlab kaam ho raha hai. **Window khuli chhodo.**

**Step 5.** Ek **dusri nayi cmd** window kholo, phir **Step 2** wali line phir chalao (usi folder me jaane ke liye)

**Step 6.** Dusri window me **purane wala program** chalao:
```
python archive_loop.py
```
**Ye window bhi khuli chhodo.**

## Dhyaan rahe

- **Laptop band = dono kaam band.** Laptop khologe to upar wale step se dobara chalana hai — kuch khota nahi, kaam wahi se aage badhta hai jahan ruka tha
- **Downloads wala purana bada folder DELETE mat karna** — asal copy usi ke andar hai, wo delete hua to ye bhi chala jayega
- Gemini key pehle se lagi hui hai — dobara kuch nahi karna
- Window me **laal rang ka error** dikhe to band mat karo — photo kheench ke Muse ko bhej do
- Kaam ho raha hai ya nahi, aise pata chalega: window me nayi line aati rahegi, aur website pe Gazette ki ginti badhti rahegi — https://satyampatelz.github.io/bihar-gazette-tracker/

---

# Bihar Gazette Tracker — Robot

An automatic tracker for the official Bihar e-Gazette
(egazette.bihar.gov.in). A small robot checks the official site every
2 minutes; whenever a new Gazette is published it downloads the PDF,
reads it, and writes a short Hindi + English summary with a short
newspaper-style headline. Summaries are added to `data/site_data_v2.json`,
which powers the Bihar Gazette Tracker website.

## How it works

1. Reads the newest 20 Gazettes from the official `Gazette.aspx` page.
2. Any PDF file name not listed in `robot/state.json` is NEW.
3. Downloads the PDF and extracts its text. Old Bihar Gazette PDFs use
   the Kruti Dev font encoding for Hindi; the summary prompt tells the
   AI this, so the Hindi is decoded correctly.
4. Creates the summary with the Google Gemini API (free tier). Models
   are tried best-first with automatic fallback, and the robot counts
   its own calls per model per day so it never crosses the free limits.
5. Appends the finished entry to `data/site_data_v2.json`.

Titles are always short headlines (about 8–12 words), never the long
official subject line. The in-force line only states a date or fact
that the document itself confirms.

## Run it on a laptop (Windows / Linux)

```bash
pip install pypdf
```

Set your own free Gemini API key (create one at aistudio.google.com →
"Get API key"). Never share the key or commit it anywhere.

Windows (cmd, one time):

```bat
setx GEMINI_API_KEY "your-key-here"
```

Then reopen cmd and run the robot in a loop:

```bash
cd robot
python robot_loop.py
```

Leave the window open. Closing it stops the robot; nothing is lost,
because the next run catches every Gazette published meanwhile.

## The old Gazettes (archive)

The main robot only watches the newest 20. To add the old Gazettes
(about 20,000, back to 2008), run the archive runner in a second
window:

```bash
cd robot
python archive_loop.py
```

It walks the official site's pages from newest to oldest and keeps
adding summaries until the day's free limit is reached, then resumes
the next day from the same page (remembered in `state.json`). It uses
only the two Lite models, so new Gazettes always get first priority.

On Linux, `pdftotext` is used instead of pypdf when available, and the
key is read from the `GEMINI_API_KEY` environment variable the same way.

## Layout

- `robot/gazette_robot.py` — one full check + summary run
- `robot/robot_loop.py` — repeats the check every 2 minutes
- `robot/archive_loop.py` — backfills the old Gazettes, page by page
- `robot/state.json` — Gazette files already known + daily model usage
- `data/site_data_v2.json` — all summaries used by the website
- `pdfs/`, `text/` — downloaded PDFs and extracted text

## Note

This is an independent helper project, not an official Government of
Bihar website. Source of all Gazettes: https://egazette.bihar.gov.in
