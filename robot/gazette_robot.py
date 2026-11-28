#!/usr/bin/env python3
"""
Bihar Gazette Tracker - robot (Step 1, Rs 0 test version)

What it does, every run:
  1. Opens the official Gazette.aspx page and reads the newest 20 Gazettes.
  2. Any Gazette whose PDF file name is not in state.json is NEW.
  3. Downloads the new PDF from the official GazettePublished folder.
  4. Extracts its text (pdftotext). Hindi in old PDFs is in Kruti Dev font
     encoding - the summary prompt tells the AI this, so it decodes it.
  5. Makes the Hindi + English summary with the Gemini API
     (key read from the GEMINI_API_KEY environment variable, never saved
     in any file). Without a key it runs in DRY-RUN mode: it saves the
     extracted text and the exact prompt it would send, and stops there.
  6. Adds the finished entry to data/site_data_v2.json (same format as the
     website uses) and remembers the Gazette in state.json.

Usage:
  python3 gazette_robot.py            # one check + process new Gazettes
  python3 gazette_robot.py --dry-run  # force dry-run even if a key exists
"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
STATE_FILE = os.path.join(BASE, "state.json")
DATA_FILE = os.path.join(ROOT, "data", "site_data_v2.json")
PDF_DIR = os.path.join(ROOT, "pdfs")
TEXT_DIR = os.path.join(ROOT, "text")
PENDING_DIR = os.path.join(BASE, "pending")
LIST_URL = "https://egazette.bihar.gov.in/GazettePrinting/Gazette.aspx"
PDF_URL = "https://egazette.bihar.gov.in/GazettePrinting/GazettePublished/{file}"
IST = timezone(timedelta(hours=5, minutes=30))

# Free-tier daily limits are per model, so the robot keeps its own count
# per model per day and stops before crossing them.
MODEL_LIMITS = {  # conservative free-tier requests/day (checked 27 Nov 2026)
    "gemini-3.8-flash": 20,
    "gemini-3.5-flash-lite": 500,
    "gemini-3.1-flash-lite": 500,
}
NEW_FIRST_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
# The API key lives in the Secure Vault (custom.google-gemini connector).
# This helper places the credential on the request; the robot never sees it.
GEMINI_HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.google-gemini/bin/gemini_generate.py")

PROMPT = """You are the summariser for the Bihar Gazette Tracker website.
Below is the raw text extracted from an official Bihar Government Gazette PDF
(Gazette No. {number}, {type}, published {date}).

IMPORTANT about the text: the Hindi parts of these PDFs are usually in the
old Kruti Dev font encoding, so they appear as Latin-letter gibberish
(for example "fcgkj" means the Hindi word for Bihar, "foHkkx" means
"department"). Read and decode that Kruti Dev Hindi properly. Some PDFs are
already in Unicode Hindi or English - use them as they are.

Write the output ONLY from what the document itself says. Never invent a
date, amount, name or fact. In particular, for the in-force (effective)
line: only state a date or fact that the document itself states (for
example an immediate-effect clause, a commencement clause, a Cabinet
approval date, or a scheme period). If the document does not confirm when
it takes effect, say exactly that it is not confirmed in this order.

Return ONLY a JSON object with these fields:
{{
  "department": "department name in English",
  "department_hi": "department name in Hindi (Devanagari)",
  "title_hi": "a SHORT headline in Hindi (Devanagari), like a newspaper
     headline, about 8 to 12 words - only the main point (what happened,
     where, for whom). Do NOT copy the long official subject sentence",
  "title_en": "a SHORT headline in English, like a newspaper headline,
     about 8 to 12 words - only the main point (what happened, where,
     for whom). Do NOT copy the long official subject sentence",
  "summary_hi": ["paragraph 1 in Hindi", "paragraph 2", "..."],
  "summary_en": ["paragraph 1 in English", "paragraph 2", "..."],
  "effective_hi": "one short line in Hindi about when it takes effect",
  "effective_en": "the same line in English",
  "effective_status": "confirmed" if the document itself states the
     in-force date/fact, otherwise "not_confirmed"
}}
The summary must cover everything important in the document: who/what it
is about, the decision taken, all amounts, dates, names and numbers, and
any approval mentioned. Write 2 to 4 paragraphs in each language, in
simple, clear language. The Hindi and English summaries must say the same
things.

DOCUMENT TEXT:
{text}
"""


def log(msg):
    print(f"[{datetime.now(IST).strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch(url, tries=5):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # the official site drops connections often
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"could not fetch {url}: {last}")


def parse_listing(html):
    """Rows of the DetailView grid: number | date | type | start | end | year | file"""
    text = re.sub(r"<[^>]+>", "|", html)
    text = re.sub(r"\s*\|\s*", "|", text)
    text = re.sub(r"\|+", "|", text)
    rows = []
    pat = re.compile(
        r"\|(\d{1,5})\|(\d{1,2})/(\d{1,2})/(\d{4})\|(Extra Ordinary|Ordinary)\|(\d+)\|(\d+)\|(\d{4})\|(\d+_\d+_\d+\.pdf)(?=\|)"
    )
    for m in pat.finditer(text):
        num, mm, dd, yyyy, typ, start, end, year, file = m.groups()
        rows.append({
            "number": num,
            "date": f"{yyyy}-{int(mm):02d}-{int(dd):02d}",
            "date_display": datetime(int(yyyy), int(mm), int(dd)).strftime("%d %b %Y"),
            "type": typ,
            "pages": int(end) - int(start) + 1,
            "year": year,
            "file": file,
        })
    return rows


def load_state():
    if os.path.exists(STATE_FILE):
        return json.load(open(STATE_FILE, encoding="utf-8"))
    return {"known_files": [], "usage": {}}


def save_state(state):
    json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _pad_date(d):
    """'2026-9-9' -> '2026-09-09'. The official grid prints dates
    without zero-padding; stored unpadded, string sorting puts
    September above November ('9' > '1'), which scrambled the
    site's newest-first order until this was fixed (28 Nov 2026)."""
    try:
        y, m, dd = (int(p) for p in str(d).split("-"))
        return f"{y:04d}-{m:02d}-{dd:02d}"
    except Exception:
        return str(d)


def _sort_key(g):
    ymd = tuple(int(p) for p in _pad_date(g["date"]).split("-"))
    return (ymd, int(g["number"]) if g["number"].isdigit() else 0)


def merge_save_data(new_entries, official_total=None):
    """Merge {file: entry} into the data file as it exists on disk NOW.
    The new-Gazette checker and the archive runner both write this file;
    merging at save time means neither can erase the other's work.
    Also refreshes data.js at the project root - that is the file the
    public website reads, so pushing it updates the site."""
    try:
        data = json.load(open(DATA_FILE, encoding="utf-8"))
    except Exception:
        data = {"gazettes": []}
    by_file = {g["file"]: g for g in data["gazettes"]}
    by_file.update(new_entries)
    for g in by_file.values():
        g["date"] = _pad_date(g.get("date", ""))
    data["gazettes"] = sorted(by_file.values(), key=_sort_key, reverse=True)
    data["last_checked"] = datetime.now(IST).strftime("%d %b %Y")
    if official_total:
        data["official_total"] = official_total
    json.dump(data, open(DATA_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(ROOT, "data.js"), "w", encoding="utf-8") as f:
        f.write("var DATA = " + json.dumps(data, ensure_ascii=False) + ";\n")


def git_push(files, message):
    """Commit and push the given project-relative files, if this folder
    is a git clone. On the laptop the first push may open a browser
    GitHub login (one time only). Any failure is logged, never fatal -
    the next push carries everything."""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return
    def run(*args, timeout=120):
        return subprocess.run(["git", "-C", ROOT, *args],
                              capture_output=True, text=True, timeout=timeout)
    try:
        if not run("config", "user.email").stdout.strip():
            run("config", "user.name", "satyampatelz")
            run("config", "user.email", "satyampatelz@users.noreply.github.com")
        run("add", "--", *files)
        committed = run("commit", "-q", "-m", message).returncode == 0
        # Someone else may have pushed meanwhile (a code fix, or the
        # other robot window) - catch up first, or the push is rejected.
        # And push even when this call committed nothing: an earlier
        # failed push may have left commits waiting on this machine.
        rb = run("pull", "--rebase", "origin", "main")
        if rb.returncode != 0:
            run("rebase", "--abort")
            if committed:
                log("GitHub se naya code milane me dikkat; agli baar phir try hoga.")
            return
        p = run("push", "-q", "origin", "main")
        if p.returncode == 0:
            if committed:
                log("GitHub pe bhej diya - website 1-2 minute me update ho jayegi.")
        else:
            log(f"GitHub push nahi hua ({p.stderr.strip()[:100]}); agli baar phir try hoga.")
    except Exception as e:
        log(f"GitHub push fail ({e}); data yahi safe hai, agli baar try hoga.")


def merge_save_state(state, known, page=None):
    """Merge into state.json on disk: union of known files, highest
    per-model usage counts, and the archive page when given."""
    try:
        disk = json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:
        disk = {}
    usage = disk.get("usage", {})
    for day, models in state.get("usage", {}).items():
        du = usage.setdefault(day, {})
        for m, c in models.items():
            du[m] = max(du.get(m, 0), c)
    out = {"known_files": sorted(set(disk.get("known_files", [])) | set(known)),
           "usage": usage}
    pg = page if page is not None else disk.get("archive_next_page",
                                                 state.get("archive_next_page"))
    if pg is not None:
        out["archive_next_page"] = pg
    json.dump(out, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out


def download_pdf(file):
    path = os.path.join(PDF_DIR, file)
    if os.path.exists(path) and open(path, "rb").read(4) == b"%PDF":
        return path
    data = fetch(PDF_URL.format(file=file))
    if data[:4] != b"%PDF":
        raise RuntimeError(f"{file}: downloaded file is not a PDF")
    open(path, "wb").write(data)
    return path


def extract_text(pdf_path, number):
    out = os.path.join(TEXT_DIR, f"{number}.txt")
    import shutil
    if shutil.which("pdftotext"):
        subprocess.run(["pdftotext", "-layout", pdf_path, out], check=True)
        return open(out, encoding="utf-8", errors="replace").read()
    # Windows laptops have no pdftotext - use pypdf (pip install pypdf)
    from pypdf import PdfReader
    reader = PdfReader(pdf_path)
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    open(out, "w", encoding="utf-8").write(text)
    return text


def usage_today(state):
    day = datetime.now(IST).strftime("%Y-%m-%d")
    return state["usage"].setdefault(day, {})


def _call_one_model(model, prompt, tmp):
    """One API call. Returns (status, text): status is ok | quota | error.
    On Muse's machine the call goes through the Secure Vault connector
    helper. Anywhere else (Sat's laptop, the future server) it uses the
    GEMINI_API_KEY environment variable directly."""
    if os.path.exists(GEMINI_HELPER):
        p = subprocess.run([sys.executable, GEMINI_HELPER, model, tmp],
                           capture_output=True, text=True, timeout=300)
        if p.returncode == 2:
            return "quota", ""
        if p.returncode != 0:
            return "error", p.stderr.strip()[:120]
        return "ok", p.stdout
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return "error", "GEMINI_API_KEY set nahi hai"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=240) as r:
            resp = json.load(r)
        return "ok", resp["candidates"][0]["content"]["parts"][0]["text"]
    except urllib.error.HTTPError as e:
        return ("quota", "") if e.code == 429 else ("error", f"HTTP {e.code}")
    except Exception as e:
        return "error", str(e)[:120]


SUMMARY_KEYS = ("department", "department_hi", "title_hi", "title_en",
                "summary_hi", "summary_en", "effective_hi", "effective_en")


def _normalize_summary(parsed):
    """Gemini mostly returns the summary as one JSON object, but
    sometimes wraps it in a list ([{...}]) or returns a summary as a
    plain string instead of a list of paragraphs. The list shape once
    crashed the archive runner with 'list indices must be integers'
    (28 Nov 2026). Unwrap/coerce what is safe; return None for
    anything unusable so the caller tries the next model."""
    if isinstance(parsed, list):
        if len(parsed) == 1 and isinstance(parsed[0], dict):
            parsed = parsed[0]
        else:
            return None
    if not isinstance(parsed, dict):
        return None
    if any(k not in parsed for k in SUMMARY_KEYS):
        return None
    for k in ("summary_hi", "summary_en"):
        v = parsed[k]
        if isinstance(v, str):
            parsed[k] = [v]
        elif isinstance(v, list):
            parsed[k] = [str(x) for x in v]
        else:
            return None
    for k in ("department", "department_hi", "title_hi", "title_en",
              "effective_hi", "effective_en"):
        if not isinstance(parsed[k], str):
            parsed[k] = str(parsed[k])
    return parsed


def call_gemini(prompt, state, dry_run, models=None):
    """Returns (parsed_json, model_used) or (None, reason)."""
    if dry_run:
        return None, "dry-run"
    usage = usage_today(state)
    os.makedirs(PENDING_DIR, exist_ok=True)
    tmp = os.path.join(PENDING_DIR, "_prompt_tmp.txt")
    open(tmp, "w", encoding="utf-8").write(prompt)
    for model in (models or NEW_FIRST_MODELS):
        if usage.get(model, 0) >= MODEL_LIMITS[model]:
            continue
        status, text = _call_one_model(model, prompt, tmp)
        if status == "quota":
            usage[model] = MODEL_LIMITS[model]  # quota over for today
            continue
        if status != "ok":
            log(f"{model} se summary nahi bani ({text}); agla model try karta hu.")
            continue
        usage[model] = usage.get(model, 0) + 1
        try:
            parsed = _normalize_summary(json.loads(text))
        except Exception:
            parsed = None
        if parsed is None:
            log(f"{model} ka jawab sahi shape me nahi tha; agla model try karta hu.")
            continue
        return parsed, model
    return None, "sab models par limit/kharabi - summary baaki hai"


def main():
    dry_run = "--dry-run" in sys.argv
    for d in (PENDING_DIR, PDF_DIR, TEXT_DIR, os.path.dirname(DATA_FILE)):
        os.makedirs(d, exist_ok=True)
    state = load_state()
    known = set(state["known_files"])

    html = fetch(LIST_URL).decode("utf-8", errors="replace")
    rows = parse_listing(html)
    if not rows:
        log("Listing page read, but no Gazette rows found - site may have changed.")
        return
    _m = re.search(r"(\d[\d,]*)\s+Published Gazettes", html)
    official_total = _m.group(1) if _m else None
    log(f"Site par abhi {len(rows)} Gazette dikhe; sabse naye: " +
        ", ".join(r["number"] for r in rows[:3]))

    new_rows = [r for r in rows if r["file"] not in known]
    if not new_rows:
        log("Koi naya Gazette nahi hai. Robot wapas so jayega.")
        merge_save_state(state, known)
        return

    added = {}
    for r in new_rows:
        log(f"NAYA Gazette mila: {r['number']} ({r['date_display']}, {r['type']})")
        pdf = download_pdf(r["file"])
        text = extract_text(pdf, r["number"])
        prompt = PROMPT.format(number=r["number"], type=r["type"],
                               date=r["date_display"], text=text[:60000])
        result, model = call_gemini(prompt, state, dry_run)
        if result is None:
            pfile = os.path.join(PENDING_DIR, r["file"].replace(".pdf", ".prompt.txt"))
            open(pfile, "w", encoding="utf-8").write(prompt)
            log(f"Summary abhi nahi bani ({model}). Text + prompt surakshit: {pfile}")
            continue
        entry = {
            "date": r["date"], "date_display": r["date_display"], "file": r["file"],
            "number": r["number"], "pages": r["pages"], "type": r["type"],
            "summary_status": "ready",
            "department": result["department"], "department_hi": result["department_hi"],
            "title_hi": result["title_hi"], "title_en": result["title_en"],
            "summary_hi": result["summary_hi"], "summary_en": result["summary_en"],
            "effective_hi": result["effective_hi"], "effective_en": result["effective_en"],
            "notifications": [], "dept_list": [result["department"]],
        }
        added[r["file"]] = entry
        known.add(r["file"])
        log(f"Summary taiyaar ({model}) - Gazette {r['number']} site data me jud gaya.")

    if added:
        merge_save_data(added, official_total=official_total)
    merge_save_state(state, known)
    if added:
        git_push(["data/site_data_v2.json", "data.js", "robot/state.json"],
                 "New Gazette: " + ", ".join(e["number"] for e in added.values()))
    log("Ho gaya.")


if __name__ == "__main__":
    main()
