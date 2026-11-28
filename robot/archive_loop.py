#!/usr/bin/env python3
"""Archive runner for the Bihar Gazette Tracker.

The main robot (robot_loop.py) watches the newest 20 Gazettes. This
runner walks the official site's older pages, newest to oldest, and
keeps adding summaries for the old Gazettes - about 20,000 of them
back to 2008 - until the day's free Gemini limit is reached. It then
waits and resumes the next day exactly where it stopped (the page
number is remembered in state.json as archive_next_page).

It uses only the two Lite models, so the best model always stays free
for brand-new Gazettes. Run it in its own window:

    python archive_loop.py

Closing the window stops it; nothing is lost.
"""
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gazette_robot as g

ARCHIVE_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def _hidden(html, name):
    m = re.search(rf'name="{name}"[^>]*value="([^"]*)"', html)
    return m.group(1) if m else ""


# The official site happily serves a real browser that clicks page by
# page, but it refuses (HTTP 500 / dropped connection) a program that
# jumps straight to a deep page from a fresh session - seen live on
# 28 Nov 2026, when direct jumps to pages 11-13 all failed while a
# browser walked to page 12 without a single error. So this walker
# keeps ONE session and steps forward one page at a time, always with
# the previous page's own form state - exactly like a person clicking.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
    "Referer": g.LIST_URL,
}


class _Walker:
    def __init__(self):
        self.reset()

    def reset(self):
        cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj))
        self.page = 0      # no page fetched yet in this session
        self.html = ""

    def _open(self, req):
        last = None
        for i in range(3):
            try:
                return self.op.open(req, timeout=60).read().decode(
                    "utf-8", errors="replace")
            except Exception as e:  # the official site drops connections often
                last = e
                time.sleep(3 * (i + 1))
        raise RuntimeError(f"site jawab nahi de raha: {last}")

    def _step(self, target):
        body = urllib.parse.urlencode({
            "__EVENTTARGET": "ctl00$ContentPlaceHolder1$DetailView",
            "__EVENTARGUMENT": f"Page${target}",
            "__VIEWSTATE": _hidden(self.html, "__VIEWSTATE"),
            "__VIEWSTATEGENERATOR": _hidden(self.html, "__VIEWSTATEGENERATOR"),
            "__EVENTVALIDATION": _hidden(self.html, "__EVENTVALIDATION"),
        }).encode()
        self.html = self._open(urllib.request.Request(
            g.LIST_URL, data=body, headers=HEADERS))
        self.page = target

    def get(self, page_no):
        if self.page == page_no and self.html:
            return self.html
        try:
            if self.page == 0 or self.page > page_no:
                self.html = self._open(urllib.request.Request(
                    g.LIST_URL, headers=HEADERS))
                self.page = 1
            while self.page < page_no:
                self._step(self.page + 1)
            return self.html
        except Exception:
            # Session may have gone stale - start once more from page 1,
            # the way a person reopening the site would.
            self.reset()
            self.html = self._open(urllib.request.Request(
                g.LIST_URL, headers=HEADERS))
            self.page = 1
            while self.page < page_no:
                self._step(self.page + 1)
            return self.html


_WALKER = _Walker()


def fetch_page(page_no):
    """One listing page of the official site, walked to like a browser."""
    try:
        return _WALKER.get(page_no)
    except Exception as e:
        _WALKER.reset()
        raise RuntimeError(f"page {page_no} nahi khula: {e}")


def save_all(state, by_file, page):
    """Merge-save, so the new-Gazette checker writing at the same time
    is never erased (and its work is never erased by us)."""
    g.merge_save_data(by_file)
    merged = g.merge_save_state(state, set(state["known_files"]), page=page)
    state.clear()
    state.update(merged)


def main():
    state = g.load_state()
    known = set(state["known_files"])
    page = int(state.get("archive_next_page", 2))
    data = json.load(open(g.DATA_FILE, encoding="utf-8"))
    by_file = {x["file"]: x for x in data["gazettes"]}
    g.log(f"Archive shuru: page {page} se, abhi tak {len(known)} Gazette ho gaye hai.")
    if page > 2:
        page -= 2
        g.log(f"Pakka karne ke liye 2 page peeche (page {page}) se phir dekh lega - "
              "koi Gazette chhoota ho to pakad lega, bane hue dobara nahi banenge.")

    empty_hits = 0
    while True:
        try:
            html = fetch_page(page)
        except Exception as e:
            g.log(f"{e} - 5 minute ruk ke phir try karega.")
            time.sleep(300)
            continue
        rows = g.parse_listing(html)
        if not rows:
            if page > 1100:
                g.log("Archive ke saare page ho gaye - purana kaam pura!")
                break
            empty_hits += 1
            g.log(f"Page {page} khaali aaya (sarkari site ki gadbad ho sakti hai) - "
                  f"5 minute ruk ke phir try karega. (khaali: {empty_hits} baar)")
            time.sleep(300)
            continue
        empty_hits = 0
        todo = [r for r in rows if r["file"] not in known]
        if not todo:
            page += 1
            merged = g.merge_save_state(state, known, page=page)
            state.clear()
            state.update(merged)
            continue
        quota_over = False
        for r in todo:
            try:
                pdf = g.download_pdf(r["file"])
                text = g.extract_text(pdf, r["number"])
            except Exception as e:
                g.log(f"Gazette {r['number']}: PDF/text fail ({e}); chhod diya.")
                known.add(r["file"])  # do not get stuck on one broken file
                continue
            prompt = g.PROMPT.format(number=r["number"], type=r["type"],
                                     date=r["date_display"], text=text[:60000])
            result, model = g.call_gemini(prompt, state, False, models=ARCHIVE_MODELS)
            if result is None:
                quota_over = True
                g.log("Aaj ki free limit khatm - archive yahi ruk gaya, kal yahi se aage badhega.")
                break
            try:
                by_file[r["file"]] = {
                    "date": r["date"], "date_display": r["date_display"], "file": r["file"],
                    "number": r["number"], "pages": r["pages"], "type": r["type"],
                    "summary_status": "ready",
                    "department": result["department"], "department_hi": result["department_hi"],
                    "title_hi": result["title_hi"], "title_en": result["title_en"],
                    "summary_hi": result["summary_hi"], "summary_en": result["summary_en"],
                    "effective_hi": result["effective_hi"], "effective_en": result["effective_en"],
                    "notifications": [], "dept_list": [result["department"]],
                }
                known.add(r["file"])
                state["known_files"] = sorted(known)
                save_all(state, by_file, page)
            except Exception as e:
                # One bad Gazette must never kill the whole run - skip
                # it (it stays unknown, so a later walk retries it).
                by_file.pop(r["file"], None)
                g.log(f"Gazette {r['number']}: entry banane me gadbad ({e}); chhod ke aage badha.")
                continue
            g.log(f"Purana Gazette jud gaya: {r['number']} ({r['date_display']}) [{model}] - kul {len(known)}")
            time.sleep(5)
        if quota_over:
            save_all(state, by_file, page)
            g.git_push(["data/site_data_v2.json", "data.js", "robot/state.json"],
                       f"Archive: up to page {page}")
            time.sleep(1800)  # check again in 30 min; a new day resets the limit
            state = g.load_state()
            known = set(state["known_files"])
            continue
        page += 1
        state["known_files"] = sorted(known)
        merged = g.merge_save_state(state, known, page=page)
        state.clear()
        state.update(merged)
        g.git_push(["data/site_data_v2.json", "data.js", "robot/state.json"],
                   f"Archive: page {page - 1} done")
        time.sleep(10)


if __name__ == "__main__":
    main()
