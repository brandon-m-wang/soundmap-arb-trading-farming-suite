#!/usr/bin/env python3
"""
soundmap_trader.py
"""

import time
import random
import logging
import sys
from pathlib import Path
from typing import Dict

from soundmap_playwright import Soundmap, PlaywrightSession

# ============================= ONE ARGUMENT ONLY =============================
if len(sys.argv) < 2 or len(sys.argv) > 3:
    print("Usage: python soundmap_trader.py <account_folder> [max_songs]")
    print("  max_songs → total songs to list (must be multiple of 8)")
    print("Examples:")
    print("  python soundmap_trader.py accounts/main        # default: 24 songs")
    print("  python soundmap_trader.py accounts/main 48    # 6×8 = 48 songs")
    exit(1)

ACCOUNT_DIR = Path(sys.argv[1]).resolve()
if not ACCOUNT_DIR.is_dir():
    print(f"Error: Folder not found → {ACCOUNT_DIR}")
    exit(1)

try:
    raw_max = sys.argv[2] if len(sys.argv) == 3 else "3"
    MAX_OFFERS = int(raw_max)
    if MAX_OFFERS <= 0:
        raise ValueError
except:
    print("Error: max_songs must be positive")
    exit(1)

# Auto-load everything
OWNER_ID_FILE = ACCOUNT_DIR / "owner_id.txt"
REFRESH_TOKEN_FILE = ACCOUNT_DIR / "refresh_token.json"
AUTH_FILE = ACCOUNT_DIR / "auth.json"
COOKIES_FILE = ACCOUNT_DIR / "cf_cookies.json"
LOG_FILE = ACCOUNT_DIR / "trader.log"
DESC_FILE = ACCOUNT_DIR / "description.txt"

if not OWNER_ID_FILE.exists():
    print(f"Error: Missing owner_id.txt in {ACCOUNT_DIR}")
    exit(1)

owner_id = OWNER_ID_FILE.read_text().strip()

# === DESCRIPTION: from file or default ===
DEFAULT_DESC = "1:2 any song, 1:1 faves, 🟩 50, 🟪 100, 🟧 250, [INSTANT ACCEPT]"

if DESC_FILE.exists():
    DESCRIPTION = DESC_FILE.read_text(encoding="utf-8").strip()
    if not DESCRIPTION:
        DESCRIPTION = DEFAULT_DESC
else:
    DESCRIPTION = DEFAULT_DESC

# Inject paths
Soundmap.AUTH_FILE = AUTH_FILE
Soundmap.REFRESH_TOKEN_FILE = REFRESH_TOKEN_FILE
PlaywrightSession.COOKIE_FILE = COOKIES_FILE

# ============================= LOGGING =============================
import colorlog
from logging import FileHandler

logging.addLevelName(21, "LISTING")
logging.addLevelName(22, "ACCEPT")
logging.addLevelName(23, "REJECT")
logging.addLevelName(24, "CANCELLED")


def listing(msg):
    logging.log(21, msg)


def accept(msg):
    logging.log(22, msg)


def reject(msg):
    logging.log(23, msg)


def cancelled(msg):
    logging.log(24, msg)


def setup_logging():
    for h in logging.root.handlers[:]:
        logging.root.removeHandler(h)
    fh = FileHandler(LOG_FILE, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)-8s - %(message)s"))
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(
        colorlog.ColoredFormatter(
            "%(log_color)s%(asctime)s - %(levelname)-8s - %(message)s",
            datefmt="%H:%M:%S",
            log_colors={
                "INFO": "green",
                "LISTING": "cyan,bold",
                "ACCEPT": "white,bold,bg_green",
                "REJECT": "white,bold,bg_red",
                "CANCELLED": "white,bold,bg_blue",
                "WARNING": "yellow",
                "ERROR": "red,bold",
            },
        )
    )
    log = logging.getLogger()
    log.setLevel(logging.INFO)
    log.addHandler(fh)
    log.addHandler(ch)


setup_logging()
log = logging.getLogger()
log.info(f"Starting trader → {owner_id[:8]}... in {ACCOUNT_DIR.name}")
log.info(f"Description → {DESCRIPTION}")

# ============================= CONFIG =============================
FAVE_ARTISTS = {"ISOKNOCK", "ISOxo", "Knock2", "Godlands", "SPORTMODE", "Tisoki"}
MIN_COINS = {"common": 50, "uncommon": 100, "rare": 250}
SONGS_PER_OFFER = 8


def normal_delay(mean: float, std: float = 2.5) -> float:
    return max(0.5, random.gauss(mean, std))


def is_tradable(song: Dict) -> bool:
    if song.get("rarity", "").lower() not in {"common", "uncommon", "rare"}:
        return False
    if song.get("type") in {"shiny", "epic", "mystic", "moment", "lyric"}:
        return False
    if any(a in song.get("artist", "") for a in FAVE_ARTISTS):
        return False
    return True


# ============================= MAIN TRADER =============================
sm = Soundmap(owner_id=owner_id, auto_solve_cf=True)
epoch = 0

while True:
    try:
        if epoch % 1 == 0:
            sm.reload_auth_token()
            try:
                sm._refresh_access_token()
            except Exception as e:
                log.warning("Could not refresh token, restarting main loop...")
                sm = Soundmap(owner_id=owner_id, auto_solve_cf=True)
                epoch = 0

        inv = sm.fetch_songs() or {}
        all_songs = [s for songs in inv.values() for s in songs]
        tradable = [s for s in all_songs if is_tradable(s)]

        # Cancel all offers
        for offer in sm.get_my_trade_offers_full() or []:
            sm.reload_auth_token()
            oid = offer["tradeOffer"]["id"]
            if sm.cancel_trade_offer(oid):
                cancelled(f"CANCELLED {oid[:8]}...")
            time.sleep(normal_delay(10))

        # List 3×8 with current description
        random.shuffle(tradable)
        to_list = tradable[: MAX_OFFERS * SONGS_PER_OFFER]
        chunks = [
            to_list[i : i + SONGS_PER_OFFER]
            for i in range(0, len(to_list), SONGS_PER_OFFER)
        ]

        for i, chunk in enumerate(chunks, 1):
            sm.reload_auth_token()
            ids = [s["id"] for s in chunk]
            success, _ = sm.create_trade_offer(ids, coins=0, note=DESCRIPTION)
            if success:
                preview = " | ".join(
                    f"{s['artist']}-{s['name']}"[:20] for s in chunk[:3]
                )
                listing(f"LISTED {i}/{MAX_OFFERS} → {preview} +{len(chunk)-3} more")
            time.sleep(normal_delay(10))

        # Process incoming trades
        for trade in sm.fetch_trade_data() or []:
            sm.reload_auth_token()
            req = trade["request"]
            if req.get("accepted"):
                continue

            trade_id = req["id"]
            username = trade["user"].get("username", "?")
            coins = req.get("coins", 0)
            you_give = trade.get("offeredSongs", [])
            they_give = trade.get("requestedSongs", [])

            protected = {"epic", "lyric", "moment"}
            if any(
                s.get("type") in protected
                or s.get("shiny")
                or s.get("artist") in FAVE_ARTISTS
                for s in you_give
            ):
                sm.reject_trade(trade_id)
                reject(f"PROTECTED → {username}")
                time.sleep(normal_delay(8))
                continue

            accept_trade = False
            reason = ""

            if len(you_give) == 1 and len(they_give) == 1:
                if any(f in they_give[0].get("artist", "") for f in FAVE_ARTISTS):
                    accept_trade = True
                    reason = "1:1 fave"

            if len(you_give) == 1 and len(they_give) == 2:
                order = {"common": 0, "uncommon": 1, "rare": 2}
                your_r = you_give[0].get("rarity", "").lower()
                their_rs = [s.get("rarity", "").lower() for s in they_give]
                if all(order.get(r, -1) >= order.get(your_r, -1) for r in their_rs):
                    accept_trade = True
                    reason = "2:1 OK"

            if coins and len(you_give) == 1:
                r = you_give[0].get("rarity", "").lower()
                if r in MIN_COINS and coins >= MIN_COINS[r]:
                    accept_trade = True
                    reason = f"coins {coins}"

            if accept_trade:
                sm.accept_trade(trade_id)
                accept(f"ACCEPT → {username} | {reason}")
            else:
                sm.reject_trade(trade_id)
                reject(f"REJECT → {username}")

            time.sleep(normal_delay(8))

        log.info(f"Cycle {epoch+1} | Listed {len(to_list)} songs")
        time.sleep(normal_delay(60, 8))
        epoch += 1

    except KeyboardInterrupt:
        log.info("Trader stopped")
        break
    except Exception as e:
        log.error(f"Error: {e}")
        time.sleep(10)

sm.close()
