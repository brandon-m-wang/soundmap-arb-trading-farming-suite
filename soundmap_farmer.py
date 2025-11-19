#!/usr/bin/env python3
"""
soundmap_farmer.py
"""

import time
import random
import math
import logging
import sys
from pathlib import Path

from soundmap_playwright import Soundmap, PlaywrightSession

if len(sys.argv) != 2:
    print("Usage: python soundmap_farmer.py <account_folder>")
    print("Example: python soundmap_farmer.py accounts/main")
    exit(1)

ACCOUNT_DIR = Path(sys.argv[1]).resolve()
if not ACCOUNT_DIR.is_dir():
    print(f"Error: Not a folder → {ACCOUNT_DIR}")
    exit(1)

# Auto-load files
OWNER_ID_FILE = ACCOUNT_DIR / "owner_id.txt"
REFRESH_TOKEN_FILE = ACCOUNT_DIR / "refresh_token.json"
AUTH_FILE = ACCOUNT_DIR / "auth.json"
COOKIES_FILE = ACCOUNT_DIR / "cf_cookies.json"
LOG_FILE = ACCOUNT_DIR / "farmer.log"

if not OWNER_ID_FILE.exists():
    print(f"Error: Missing owner_id.txt in {ACCOUNT_DIR}")
    exit(1)

owner_id = OWNER_ID_FILE.read_text().strip()

# Inject paths
Soundmap.AUTH_FILE = AUTH_FILE
Soundmap.REFRESH_TOKEN_FILE = REFRESH_TOKEN_FILE
PlaywrightSession.COOKIE_FILE = COOKIES_FILE

import colorlog
from logging import FileHandler

CLAIMING = 25
CLAIMED = 26
logging.addLevelName(CLAIMING, "CLAIMING")
logging.addLevelName(CLAIMED, "CLAIMED")


def setup_logging():
    for h in logging.root.handlers[:]:
        logging.root.removeHandler(h)

    # File: plain text
    file_handler = FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    )

    # Console: your beautiful colors
    console_fmt = colorlog.ColoredFormatter(
        "%(log_color)s%(asctime)s - %(levelname)-8s - %(message)s",
        datefmt="%H:%M:%S",
        reset=True,
        log_colors={
            "INFO": "green",
            "CLAIMING": "cyan,bold",
            "CLAIMED": "white,bold,bg_green",
            "WARNING": "yellow",
            "ERROR": "red",
        },
        secondary_log_colors={
            "INFO": {
                "FILTERED": "yellow",
                "MOVING": "purple",
                "WAITING": "light_magenta",
            }
        },
    )
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(console_fmt)

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    # Add .claiming() and .claimed()
    def claiming(message: str, *args, **kwargs):
        logger.log(CLAIMING, message, *args, **kwargs)

    def claimed(message: str, *args, **kwargs):
        logger.log(CLAIMED, message, *args, **kwargs)

    logger.claiming = claiming
    logger.claimed = claimed


setup_logging()
log = logging.getLogger()
log.info(f"Starting farmer → {owner_id[:8]}... in {ACCOUNT_DIR.name}")

# ============================= HARDcoded SETTINGS =============================
MAX_DISTANCE_MILES = 0.2
STEP_DISTANCE_MILES = 0.4
WANDER_STD_MILES = 0.3
START_LAT, START_LNG = 40.754114, -73.986308

MANHATTAN_POLYGON = [
    (40.795410, -73.941902),
    (40.803791, -73.966664),
    (40.706000, -74.006922),
    (40.748850, -74.006912),
]


def haversine(lat1, lon1, lat2, lon2):
    R = 3958.8
    a = (
        math.sin(math.radians(lat2 - lat1) / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * R * math.asin(math.sqrt(a))


def point_in_polygon(lat, lng, poly):
    inside = False
    n = len(poly)
    p1x, p1y = poly[0]
    for i in range(n + 1):
        p2x, p2y = poly[i % n]
        if lng > min(p1y, p2y):
            if lng <= max(p1y, p2y):
                if lat <= max(p1x, p2x):
                    if p1y != p2y:
                        xinters = (lng - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or lat <= xinters:
                            inside = not inside
        p1x, p1y = p2x, p2y
    return inside


# ============================= FARMER =============================
sm = Soundmap(owner_id=owner_id, auto_solve_cf=True)
lat, lng = START_LAT, START_LNG
prev_dlat = prev_dlng = 0.0
epoch = 0

while True:
    try:
        if epoch % 5 == 0:
            sm.reload_auth_token()
            sm._refresh_access_token()

        drops = sm.fetch_drops(lat, lng) or []
        claimable = [
            d
            for d in drops
            if d.get("resetsAt") is None
            and haversine(lat, lng, d["lat"], d["lng"]) <= MAX_DISTANCE_MILES
        ]

        if claimable:
            log.info(
                f"Filtered: {len(claimable)}/{len(drops)} drops within {MAX_DISTANCE_MILES:.2f} mi",
                extra={"secondary": "FILTERED"},
            )

        for drop in claimable:
            sm.reload_auth_token()
            dist = haversine(lat, lng, drop["lat"], drop["lng"])
            log.claiming(
                f"{drop['rarity'].upper()} → {drop['id'][:8]} | Cost: {drop['openPrice']} | {dist:.3f} mi"
            )
            time.sleep(max(1.0, random.gauss(12.5, 2.0)))
            result = sm.claim_point(drop["id"])
            if result and "song" in result:
                s = result["song"]
                log.claimed(
                    f"CLAIMED → '{s['name']}' by {s['artist']} (+{s['coinValue']} coins)"
                )
            time.sleep(1.5)

        # Move
        move_delay = max(1.0, random.gauss(5.0, 1.5))
        log.info(f"Waiting {move_delay:.2f} min...", extra={"secondary": "WAITING"})
        time.sleep(move_delay * 60)

        step_lat = -STEP_DISTANCE_MILES / 69.0
        step_lng = random.gauss(0, STEP_DISTANCE_MILES / 85.0)
        wander_lat = random.gauss(0, WANDER_STD_MILES / 69.0)
        wander_lng = random.gauss(0, WANDER_STD_MILES / 85.0)

        new_lat = lat + step_lat + wander_lat
        new_lng = lng + step_lng + wander_lng

        if not point_in_polygon(new_lat, new_lng, MANHATTAN_POLYGON):
            new_lat = lat + random.gauss(0, 0.002)
            new_lng = lng + random.gauss(0, 0.002)

        lat, lng = new_lat, new_lng
        log.info(f"Moved to ({lat:.6f}, {lng:.6f})", extra={"secondary": "MOVING"})
        epoch += 1

    except KeyboardInterrupt:
        log.info("Stopped by user")
        break
    except Exception as e:
        log.error(f"Error: {e}")
        time.sleep(10)

sm.close()
