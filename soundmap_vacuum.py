#!/usr/bin/env python3
"""
soundmap_accept_all.py
"""

import time
import random
import logging
import sys
from pathlib import Path

from soundmap_playwright import Soundmap, PlaywrightSession

# ============================= CLI =============================
if len(sys.argv) != 2:
    print("Usage: python soundmap_accept_all.py <account_folder>")
    print("Example: python soundmap_accept_all.py accounts/main")
    print("Warning: This script ACCEPTS EVERY INCOMING TRADE — no protection!")
    exit(1)

ACCOUNT_DIR = Path(sys.argv[1]).resolve()
if not ACCOUNT_DIR.is_dir():
    print(f"Error: Folder not found → {ACCOUNT_DIR}")
    exit(1)

# Auto-load
OWNER_ID_FILE = ACCOUNT_DIR / "owner_id.txt"
REFRESH_TOKEN_FILE = ACCOUNT_DIR / "refresh_token.json"
AUTH_FILE = ACCOUNT_DIR / "auth.json"
COOKIES_FILE = ACCOUNT_DIR / "cf_cookies.json"
LOG_FILE = ACCOUNT_DIR / "accept_all.log"

if not OWNER_ID_FILE.exists():
    print(f"Error: Missing owner_id.txt in {ACCOUNT_DIR}")
    exit(1)

owner_id = OWNER_ID_FILE.read_text().strip()

# Inject paths
Soundmap.AUTH_FILE = AUTH_FILE
Soundmap.REFRESH_TOKEN_FILE = REFRESH_TOKEN_FILE
PlaywrightSession.COOKIE_FILE = COOKIES_FILE

# ============================= LOGGING =============================
import colorlog
from logging import FileHandler

logging.addLevelName(22, "ACCEPT")


def accept(msg):
    logging.log(22, msg)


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
                "ACCEPT": "white,bold,bg_green",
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

log.info("TRADE BLACK HOLE ACTIVATED")
log.info(f"Account → {owner_id[:8]}... ({ACCOUNT_DIR.name})")
log.info("Warning: ACCEPTING EVERY INCOMING TRADE — NO PROTECTION!")

# ============================= GO =============================
sm = Soundmap(owner_id=owner_id, auto_solve_cf=True)
cycle = 0

try:
    while True:
        cycle += 1
        try:
            if cycle % 15 == 0:
                sm.reload_auth_token()

            trades = sm.fetch_trade_data() or []
            incoming = [
                t for t in trades if t.get("request", {}).get("accepted") is False
            ]

            if not incoming:
                log.info("No pending trades")
            else:
                log.info(f"Found {len(incoming)} incoming trade(s) → ACCEPTING ALL")

            for trade in incoming:
                req = trade["request"]
                user = trade["user"]
                trade_id = req["id"]
                username = user.get("username", "unknown")
                coins = req.get("coins", 0)
                they_give = len(trade.get("requestedSongs", []))
                you_give = len(trade.get("offeredSongs", []))

                # ACCEPT EVERYTHING
                if sm.accept_trade(trade_id):
                    accept(
                        f"ACCEPTED → {username} | +{they_give} songs | -{you_give} songs | {coins} coins"
                    )
                else:
                    log.error(f"Failed to accept trade from {username}")

                time.sleep(max(3.5, random.uniform(3, 4)))  # human-like

            time.sleep(max(3.5, random.uniform(3, 4)))

        except Exception as e:
            log.error(f"Error in cycle {cycle}: {e}")
            time.sleep(10)

except KeyboardInterrupt:
    log.info("Trade vacuum deactivated by user")
finally:
    sm.close()
    log.info("Session ended.")
