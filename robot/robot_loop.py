#!/usr/bin/env python3
"""Keeps the Gazette robot running: one check every 2 minutes, forever.
Leave this window open. Close the window (or press Ctrl+C) to stop.
If the laptop was off for a while, nothing is lost - the next check
catches every Gazette that arrived meanwhile."""
import time
from datetime import datetime
import gazette_robot

while True:
    try:
        gazette_robot.main()
    except Exception as e:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] ek check fail hua ({e}); 2 minute baad phir try karega.", flush=True)
    time.sleep(120)
