#!/usr/bin/env python3
"""
soundmap_dumper.py
"""

import time
import random
import logging
import sys
import uuid
from pathlib import Path

from soundmap_playwright import Soundmap, PlaywrightSession

# ============================= CLI =============================
if len(sys.argv) != 3:
    print("Usage: python soundmap_dumper.py <account_folder> <target_user_id>")
    print(
        "Example: python soundmap_dumper.py accounts/main 1e27a47b-8c0b-410d-a03c-87677226de77"
    )
    exit(1)

ACCOUNT_DIR = Path(sys.argv[1]).resolve()
TARGET_USER_ID = sys.argv[2].strip()

if not ACCOUNT_DIR.is_dir():
    print(f"Folder not found: {ACCOUNT_DIR}")
    exit(1)

# Auto-load
OWNER_ID_FILE = ACCOUNT_DIR / "owner_id.txt"
REFRESH_TOKEN_FILE = ACCOUNT_DIR / "refresh_token.json"
AUTH_FILE = ACCOUNT_DIR / "auth.json"
COOKIES_FILE = ACCOUNT_DIR / "cf_cookies.json"

if not OWNER_ID_FILE.exists():
    print(f"Missing owner_id.txt in {ACCOUNT_DIR}")
    exit(1)

owner_id = OWNER_ID_FILE.read_text().strip()

# Inject paths
Soundmap.AUTH_FILE = AUTH_FILE
Soundmap.REFRESH_TOKEN_FILE = REFRESH_TOKEN_FILE
PlaywrightSession.COOKIE_FILE = COOKIES_FILE

# Logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(message)s", datefmt="%H:%M:%S"
)
log = logging.getLogger()

log.info(f"My account   → {owner_id[:8]}... ({ACCOUNT_DIR.name})")
log.info(f"Target user  → {TARGET_USER_ID}")

# ============================= GO =============================
sm = Soundmap(owner_id=owner_id, auto_solve_cf=True)

try:
    sm.reload_auth_token()

    # 1. Fetch target profile + songs
    log.info("Fetching target inventory...")
    target_songs_data = sm.fetch_songs(owner_id=TARGET_USER_ID)
    if not target_songs_data:
        log.error("Failed to fetch target songs – invalid ID or private")
        exit(1)

    target_songs = [s for songs in target_songs_data.values() for s in songs]
    if not target_songs:
        log.error("Target has no visible songs!")
        exit(1)

    # Get username
    try:
        profile_url = f"https://api10.soundmap.dev/trpc/user?batch=1&input=%7B%220%22%3A%7B%22userId%22%3A%22{TARGET_USER_ID}%22%7D%7D"
        resp = sm.http.get(profile_url, headers=sm.headers).json()
        target_username = resp[0]["result"]["data"]["username"]
    except:
        target_username = "unknown_user"

    log.info(f"TARGET LOCKED → @{target_username} | {len(target_songs)} songs visible")

    # 2. My inventory
    log.info("Fetching my inventory...")
    my_songs_data = sm.fetch_songs() or {}
    my_songs = [s for songs in my_songs_data.values() for s in songs]
    my_song_ids = [s["id"] for s in my_songs]

    if not my_song_ids:
        log.error("You have no songs to offer!")
        exit(1)

    # 3. My coins
    try:
        my_profile = sm.http.get(
            f"https://api10.soundmap.dev/trpc/user?batch=1&input=%7B%220%22%3A%7B%22userId%22%3A%22{owner_id}%22%7D%7D",
            headers=sm.headers,
        ).json()
        my_coins = my_profile[0]["result"]["data"]["coins"]
    except:
        my_coins = 0

    log.info(
        f"You have {len(my_song_ids)} songs + {my_coins:,} coins → offering EVERYTHING"
    )

    # 4. Cancel existing offers
    log.info("Cancelling all existing offers...")
    for offer in sm.get_my_trade_offers_full() or []:
        sm.cancel_trade_offer(offer["tradeOffer"]["id"])
        time.sleep(2)

    # 5. Split my songs into 8-song chunks
    SONGS_PER_OFFER = 8
    chunks = [
        my_song_ids[i : i + SONGS_PER_OFFER]
        for i in range(0, len(my_song_ids), SONGS_PER_OFFER)
    ]
    num_offers = len(chunks)

    if num_offers == 0:
        log.error("No chunks created")
        exit(1)

    # Split coins
    coins_per_offer = my_coins // num_offers
    remainder = my_coins % num_offers

    log.info(f"Launching {num_offers} MULTI-TARGET nuclear offers...")
    log.info(f"Each offer targets a DIFFERENT random song from @{target_username}")

    successful = 0
    for i, chunk in enumerate(chunks):
        # Pick a DIFFERENT random song each time
        target_song = random.choice(target_songs)
        target_song_id = target_song["id"]
        artist = target_song["artist"]
        name = target_song["name"]
        rarity = target_song.get("rarity", "unknown")

        coins_this = coins_per_offer + (1 if i < remainder else 0)
        request_id = str(uuid.uuid4())

        payload = {
            "0": {
                "requestSongIds": [target_song_id],
                "requestSongOwnerId": TARGET_USER_ID,
                "songIds": chunk,
                "coins": coins_this,
                "requestId": request_id,
                "note": "",
            }
        }

        try:
            resp = sm.http.post(
                f"{sm.API_BASE}/trpc/createProposedTradeRequest?batch=1",
                json=payload,
                headers=sm.headers,
            )

            if resp.ok:
                log.info(
                    f"OFFER {i+1}/{num_offers} → {artist} – {name} [{rarity}] | +{len(chunk)} songs + {coins_this:,} coins"
                )
                successful += 1
            else:
                log.error(f"OFFER {i+1} FAILED → {resp.status} {resp.text[:100]}")
        except Exception as e:
            log.error(f"OFFER {i+1} EXCEPTION: {e}")

        time.sleep(random.uniform(7, 13))

    log.info(f"Target: @{target_username}")
    log.info(f"Offers sent: {successful}/{num_offers}")
    log.info(f"Songs offered: {len(my_song_ids)}")
    log.info(f"Coins offered: {my_coins:,}")

except KeyboardInterrupt:
    log.info("Sniper stopped by user")
except Exception as e:
    log.error(f"Fatal error: {e}")
finally:
    sm.close()
    log.info("Sniper terminated.")
