"""
soundmap_playwright.py
"""

import json
import time
import uuid
import logging
import urllib.parse
from pathlib import Path
from typing import List, Dict, Optional

from playwright.sync_api import sync_playwright

import argparse
from pathlib import Path

# ------------------------------------------------------------------
# Logging
# ------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
)


# ------------------------------------------------------------------
# PlaywrightSession – mimics requests.Session with cookie persistence
# ------------------------------------------------------------------
class PlaywrightSession:
    HEADERS = {
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Platform": "ios",
        "User-Agent": "Mmap/650 CFNetwork/3826.400.120 Darwin/24.3.0",
        "Timezone": "America/Chicago",
    }

    def __init__(self, auth_token: str = "", headless: bool = True):
        self.auth_token = auth_token
        self.headless = headless
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        # Clear cookie file to avoid stale session data
        if self.COOKIE_FILE.exists():
            self.COOKIE_FILE.unlink()
            logging.info("Cleared cf_cookies.json")

    def _ensure_browser(self):
        if self._playwright is not None:
            return

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=3,
            locale="en-US",
            timezone_id="America/Chicago",
            user_agent=self.HEADERS["User-Agent"],
        )

        # Stealth
        self._context.add_init_script(
            """
            Object.defineProperty(navigator, 'webdriver', {get: () => false});
            window.chrome = { runtime: {} };
            Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
            Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3]});
            """
        )

        if self.COOKIE_FILE.exists():
            try:
                cookies = json.loads(self.COOKIE_FILE.read_text())
                self._context.add_cookies(cookies)
                logging.info("Loaded %d cookies", len(cookies))
            except json.JSONDecodeError:
                logging.warning("Invalid cookie JSON – starting fresh")

        self._page = self._context.new_page()
        self._page.set_extra_http_headers(self.HEADERS)

    def _solve_cloudflare(self, url: str):
        logging.info("Solving Cloudflare on %s", url)
        self._ensure_browser()
        self._page.goto(url, wait_until="networkidle", timeout=60_000)

        try:
            self._page.wait_for_selector(
                "iframe[title*='challenge']", state="detached", timeout=30_000
            )
        except:
            pass

        time.sleep(2)
        cookies = self._context.cookies()
        self.COOKIE_FILE.write_text(json.dumps(cookies, indent=2))
        logging.info("Cloudflare solved – %d cookies saved", len(cookies))

    def _request(self, method: str, url: str, **kwargs):
        self._ensure_browser()

        headers = {**self.HEADERS, **kwargs.get("headers", {})}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        if "auth.refreshToken" in url:
            headers.pop("Authorization", None)

        options = {"method": method, "headers": headers, "timeout": 30_000}
        if "json" in kwargs:
            options["data"] = json.dumps(kwargs["json"])
        elif "data" in kwargs:
            options["data"] = kwargs["data"]

        resp = self._page.request.fetch(url, **options)

        if not resp.ok:
            body = resp.body().decode("utf-8", errors="ignore")
            raise Exception(f"HTTP {resp.status} – {body}")

        cookies = self._context.cookies()
        self.COOKIE_FILE.write_text(json.dumps(cookies, indent=2))
        return resp

    def get(self, url: str, **kwargs):
        return self._request("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self._request("POST", url, **kwargs)

    def json(self, url: str, get: bool = False, **kwargs):
        resp = self.get(url, **kwargs) if get else self.post(url, **kwargs)
        return resp.json()

    def close(self):
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()


# ------------------------------------------------------------------
# Soundmap API Client
# ------------------------------------------------------------------
class Soundmap:

    # ------------------------------------------------------------------
    # Add near the top with other constants
    # ------------------------------------------------------------------
    API_BASE = "https://api10.soundmap.dev"

    # TRPC Endpoints
    API_REFRESH_TOKEN = "/trpc/auth.refreshToken"
    API_SONG = "/trpc/song"
    API_SONGS2 = "/trpc/songs2"
    API_NOTIFS = "/trpc/notifs?batch=1&input=%7B%7D"
    API_UNREAD_NOTIFICATIONS_COUNT = (
        "/trpc/unreadNotificationsCount?batch=1&input=%7B%7D"
    )
    API_OPEN_TRADE_OFFERS = "/trpc/openTradeOffers?batch=1&input=%7B%7D"
    API_CREATE_TRADE_OFFER = "/trpc/createTradeOffer?batch=1"
    API_DELETE_TRADE_OFFER = "/trpc/deleteTradeOffer?batch=1"
    API_ACCEPT_TRADE_OFFER = "/trpc/acceptTradeRequest?batch=1"
    API_SEND_TRADE_ACCEPTANCE_EMOJI = "/trpc/sendTradeRequestAcceptanceEmoji?batch=1"
    API_REJECT_TRADE_OFFER = "/trpc/rejectTradeRequest?batch=1"
    API_SEND_TRADE_REJECTION_EMOJI = "/trpc/sendTradeRequestRejectionEmoji?batch=1"
    API_CLAIM_LOOTBOX = "/trpc/openLootbox?batch=1"
    API_CLAIM_COINS = "/trpc/claimDailyFreeCoins?batch=1"
    API_SET_BIO = "/trpc/setBio?batch=1"
    API_OPEN_TRADE_REQUESTS_OFFERS = (
        "/trpc/openTradeRequests,openTradeOffers?batch=1&input=%7B%7D"
    )
    API_ARTIST_QUESTS = "/trpc/artistQuests?batch=1&input=%7B%7D"
    API_COMPLETE_ARTIST_QUEST = "/trpc/completeArtistQuest?batch=1"
    API_TRADE_OFFERS_SEARCH = "/trpc/tradeOffers?batch=1"
    API_REROLL_ARTIST_QUEST = "/trpc/rerollArtistQuest?batch=1"
    API_ADD_SONG_TO_FOLDER = "/trpc/addSongsToFolder?batch=1"
    API_REMOVE_SONG_FROM_FOLDER = "/trpc/removeSongsFromFolder?batch=1"

    def __init__(
        self, refresh_token: str = "", owner_id: str = "", auto_solve_cf: bool = True
    ):
        self.refresh_token = refresh_token
        self.owner_id = owner_id
        self.access_token = None
        self.http = PlaywrightSession(auth_token="", headless=True)
        self.headers = {
            "Content-Type": "application/json",
            "Version": "2.5.2.0",
            "Platform": "ios",
            "User-Agent": "Mmap/915 CFNetwork/3860.100.1 Darwin/25.0.0",
        }

        # CRITICAL FIX: Load refresh token from the injected path, NOT hardcoded
        if not self.refresh_token and self.REFRESH_TOKEN_FILE.exists():
            try:
                data = json.loads(self.REFRESH_TOKEN_FILE.read_text())
                self.refresh_token = data["refreshToken"]
                logging.info(f"Loaded refresh token from {self.REFRESH_TOKEN_FILE}")
            except Exception as e:
                logging.warning(f"Failed to load refresh token: {e}")

        if self.refresh_token:
            if auto_solve_cf:
                self._solve_cloudflare_first()
            self._refresh_access_token()
        else:
            logging.warning("No refresh token found – API calls will fail")

    def _solve_cloudflare_first(self):
        logging.info("Solving Cloudflare on startup...")
        self.http._solve_cloudflare("https://api10.soundmap.dev")

    def reload_auth_token(self):
        """Call this periodically from your trader to pick up fresh token"""
        if self._load_auth_from_file():
            logging.info("Hot-reloaded authToken from file")

    def _load_auth_from_file(self) -> bool:
        """
        Load authToken directly from auth.json if it exists and is recent.
        Returns True if loaded successfully.
        """
        if not self.AUTH_FILE.exists():
            return False

        try:
            data = json.loads(self.AUTH_FILE.read_text())
            token = data.get("authToken")

            if not token:
                return False

            self.access_token = token
            self.http.auth_token = token
            logging.info("Loaded valid authToken from auth.json")
            return True
        except Exception as e:
            logging.warning(f"Failed to load auth from file: {e}")
            return False

    def _refresh_access_token(self):
        url = f"{self.API_BASE}{self.API_REFRESH_TOKEN}"
        payload = {"refreshToken": self.refresh_token}

        try:
            logging.info("Refreshing access token...")
            resp = self.http.post(url, json=payload, headers=self.headers)
            data = resp.json()
            result = data["result"]["data"]

            # Update tokens
            new_auth = result["authToken"]
            new_refresh = result.get("refreshToken", self.refresh_token)

            self.access_token = new_auth
            self.http.auth_token = new_auth

            if new_refresh != self.refresh_token:
                self.refresh_token = new_refresh
                logging.info("Refresh token updated")

            # === PERSIST BOTH TOKENS WITH EXPIRY ===
            auth_data = {
                "authToken": new_auth,
                "refreshToken": self.refresh_token,
                "refreshedAt": time.time(),
            }

            self.AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
            self.AUTH_FILE.write_text(json.dumps(auth_data, indent=2))
            logging.info("Persisted authToken + refreshToken → data/auth.json")

            # Backward compat: also update old file
            self.REFRESH_TOKEN_FILE.write_text(
                json.dumps({"refreshToken": self.refresh_token})
            )

        except Exception as e:
            logging.error(f"Token refresh failed: {e}")
            raise RuntimeError("Could not refresh access token.")

    def refresh_token_now(self):
        self._refresh_access_token()

    def _request_with_retry(self, method: str, url: str, **kwargs):
        try:
            return self.http._request(method, url, **kwargs)
        except Exception as e:
            if "401" in str(e):
                logging.warning("401 Unauthorized – refreshing token...")
                self._refresh_access_token()
                return self.http._request(method, url, **kwargs)
            raise

    def json(self, url: str, get: bool = False, **kwargs):
        resp = self._request_with_retry("GET" if get else "POST", url, **kwargs)
        return resp.json()

    def get(self, url: str, **kwargs):
        return self._request_with_retry("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self._request_with_retry("POST", url, **kwargs)

    def build_url_song(self, song_id: str) -> str:
        params = {"batch": 1, "input": json.dumps({"0": {"id": song_id}})}
        return f"{self.API_BASE}{self.API_SONG}?{urllib.parse.urlencode(params)}"

    def cancel_trade_offer(self, offer_id: str) -> bool:
        """
        Cancel an existing outgoing trade offer by its offerId
        Endpoint: POST https://api10.soundmap.dev/trpc/deleteTradeOffer?batch=1
        Returns True if successful
        """
        url = f"{self.API_BASE}/trpc/deleteTradeOffer?batch=1"
        payload = {"0": {"offerId": offer_id}}

        try:
            data = self.post(url, json=payload, headers=self.headers).json()

            logging.info(f"Cancelled trade offer {offer_id[:8]}...")
            return True
        except Exception as e:
            logging.error(f"Exception while cancelling offer {offer_id[:8]}...: {e}")
            return False

    def get_my_trade_offers_full(self) -> List[Dict]:
        """Returns full outgoing offers with songs (for 9-song logic)"""
        url = f"{self.API_BASE}{self.API_OPEN_TRADE_REQUESTS_OFFERS}"
        try:
            data = self.http.get(url, headers=self.headers).json()
            return data[1]["result"]["data"]  # Full offer objects
        except Exception as e:
            return []

    def search_song(self, song_id: str) -> Optional[Dict]:
        url = self.build_url_song(song_id)
        try:
            data = self.http.get(url, headers=self.headers).json()
            result = data[0]["result"]["data"]["song"]
            owner = data[0]["result"]["data"]["owner"]
            return {
                "song": {
                    "song_id": result["id"],
                    "song_name": result["name"],
                    "coin_value": result["coinValue"],
                    "artist": result["artist"],
                    "artist_id": result["artistId"],
                    "image_url": result["imageUrl"],
                    "preview_url": result["previewUrl"],
                    "genre": result["genre"],
                    "rarity": result["rarity"],
                    "owner_id": result["ownerId"],
                    "colors": result["colors"],
                    "comment_count": result["commentCount"],
                    "owner_username": owner["username"],
                    "owner_image_url": owner["imageUrl"],
                    "owner_songs_seen": owner["songsSeen"],
                    "owner_trades_completed": owner["tradesCompleted"],
                    "owner_coins": owner["coins"],
                    "owner_favourite_artists": owner["favouriteArtists"],
                    "owner_background_image_url": owner.get("backgroundImageUrl"),
                    "owner_bio": owner.get("bio"),
                }
            }
        except Exception as e:
            logging.error("Error searching song %s: %s", song_id, e)
            return None

    def fetch_songs(
        self, owner_id: Optional[str] = None
    ) -> Optional[Dict[str, List[Dict]]]:
        owner_id = owner_id or self.owner_id
        encoded = urllib.parse.quote(json.dumps({"0": {"ownerId": owner_id}}))
        url = f"{self.API_BASE}{self.API_SONGS2}?batch=1&input={encoded}"

        try:
            data = self.http.get(url, headers=self.headers).json()
            songs = data[0]["result"]["data"]["songs"]  # Access songs correctly

            songs_by_rarity = {
                "common": [],
                "uncommon": [],
                "rare": [],
                "epic": [],
                "shiny": [],
                "other": [],
            }

            for song in songs:
                entry = {
                    "id": song["id"],
                    "name": song["name"],
                    "artist": song["artist"],
                    "genre": song["genre"],
                    "imageUrl": song["imageUrl"],
                    "previewUrl": song.get("previewUrl"),
                    "rarity": song["rarity"],
                    "type": song.get("type", "normal"),
                }

                if song.get("type") == "shiny":
                    songs_by_rarity["shiny"].append(entry)
                elif song["rarity"] in songs_by_rarity:
                    if song.get("type") == "mystic":
                        songs_by_rarity["epic"].append(entry)
                    else:
                        songs_by_rarity[song["rarity"]].append(entry)
                else:
                    songs_by_rarity["other"].append(entry)

            Path("data").mkdir(exist_ok=True)
            Path("data/songs_by_rarity.json").write_text(
                json.dumps(songs_by_rarity, indent=4)
            )
            return songs_by_rarity
        except Exception as e:
            logging.error("Failed to fetch songs: %s", e)
            return None

    def fetch_drops(self, lat: float, lng: float) -> Optional[List[Dict]]:
        input_data = {"0": {"lat": lat, "lng": lng}}
        encoded = urllib.parse.quote(json.dumps(input_data))
        url = f"{self.API_BASE}/trpc/points?batch=1&input={encoded}"
        try:
            resp = self.http.get(url, headers=self.headers)
            data = resp.json()

            if not data or "result" not in data[0]:
                logging.warning("No result in points response")
                return None

            drops = data[0]["result"]["data"]
            if not isinstance(drops, list):
                logging.warning(f"Expected list of drops, got {type(drops)}: {drops}")
                return None

            logging.info(f"Fetched {len(drops)} drops")
            return drops

        except Exception as e:
            logging.error("Failed to fetch drops: %s", e)
            return None

    def claim_point(self, point_id: str) -> Optional[Dict]:
        payload = {"0": {"pointId": point_id}}

        url = f"{self.API_BASE}/trpc/claimPoint?batch=1"
        try:
            data = self.http.post(url, json=payload, headers=self.headers).json()
            logging.info("Claim point response: %s", data)
            result = data[0]["result"]["data"]
            Path("data").mkdir(exist_ok=True)
            Path(f"data/claim_{point_id}.json").write_text(json.dumps(result, indent=4))
            return result
        except Exception as e:
            logging.error("Failed to claim point %s: %s", point_id, e)
            return None

    def create_trade_offer(
        self, song_ids: List[str], coins: int = 0, note: str = ""
    ) -> tuple:
        offer_id = str(uuid.uuid4())
        payload = {
            "0": {
                "songIds": song_ids,
                "coins": coins,
                "note": note,
                "offerId": offer_id,
            }
        }
        url = f"{self.API_BASE}{self.API_CREATE_TRADE_OFFER}"
        try:
            resp = self.http.post(url, json=payload, headers=self.headers)
            return resp.status == 200, offer_id
        except Exception as e:
            logging.error("Error creating trade: %s", e)
            return False, None

    def delete_trade_offer(self, offer_id: str) -> bool:
        payload = {"0": {"offerId": offer_id}}
        url = f"{self.API_BASE}{self.API_DELETE_TRADE_OFFER}"
        try:
            return self.http.post(url, json=payload, headers=self.headers).status == 200
        except Exception as e:
            logging.error("Error deleting trade: %s", e)
            return False

    def fetch_trade_data(self) -> List[Dict]:
        url = f"{self.API_BASE}{self.API_NOTIFS}"
        try:
            data = self.http.get(url, headers=self.headers).json()
            return [
                n
                for n in data[0]["result"]["data"]["notifs"]
                if n["type"] == "trade_request" and not n["request"]["accepted"]
            ]
        except Exception as e:
            logging.error("Error fetching trades: %s", e)
            return []

    def parse_trades(self, active_trades: List[Dict]) -> List[Dict]:
        trades = []
        for trade in active_trades:
            req = trade["request"]
            user = trade["user"]
            offered = [
                {
                    "song_id": s["id"],
                    "song_name": s["name"],
                    "song_coin_value": s["coinValue"],
                    "song_artist": s["artist"],
                    "song_image_url": s["imageUrl"],
                    "song_preview_url": s.get("previewUrl"),
                    "song_genre": s["genre"],
                    "song_rarity": s["rarity"],
                    "song_type": s.get("type", "normal"),
                }
                for s in trade["offeredSongs"]
            ]
            requested = [
                {
                    "song_id": s["id"],
                    "song_name": s["name"],
                    "song_coin_value": s["coinValue"],
                    "song_artist": s["artist"],
                    "song_image_url": s["imageUrl"],
                    "song_preview_url": s.get("previewUrl"),
                    "song_genre": s["genre"],
                    "song_rarity": s["rarity"],
                    "song_type": s.get("type", "normal"),
                }
                for s in trade["requestedSongs"]
            ]
            trades.append(
                {
                    "trade_id": req["id"],
                    "trade_username": user["username"],
                    "trade_user_id": user["id"],
                    "trade_user_coins": user["coins"],
                    "trade_user_image": user["imageUrl"],
                    "trade_coins": req["coins"],
                    "trade_note": req["note"],
                    "offered_songs": offered,
                    "requested_songs": requested,
                }
            )
        return trades

    def notification_count(self) -> Optional[int]:
        url = f"{self.API_BASE}{self.API_UNREAD_NOTIFICATIONS_COUNT}"
        try:
            data = self.http.get(url, headers=self.headers).json()
            return data[0]["result"]["data"]["count"]
        except Exception as e:
            logging.error("Error getting notification count: %s", e)
            return None

    def accept_trade(
        self, trade_id: str, emoji: Optional[str] = None, note: str = ""
    ) -> bool:
        payload = {"0": {"tradeRequestId": trade_id}}
        url = f"{self.API_BASE}{self.API_ACCEPT_TRADE_OFFER}"
        try:
            self.http.post(url, json=payload, headers=self.headers)
            if emoji:
                self.http.post(
                    f"{self.API_BASE}{self.API_SEND_TRADE_ACCEPTANCE_EMOJI}",
                    json={"0": {"emoji": emoji, "tradeRequestId": trade_id}},
                    headers=self.headers,
                )
            elif note:
                self.http.post(
                    f"{self.API_BASE}{self.API_SEND_TRADE_ACCEPTANCE_EMOJI}",
                    json={"0": {"tradeRequestId": trade_id, "text": note}},
                    headers=self.headers,
                )
            return True
        except Exception as e:
            logging.error("Error accepting trade: %s", e)
            return False

    def reject_trade(
        self, trade_id: str, emoji: Optional[str] = None, note: str = ""
    ) -> bool:
        payload = {"0": {"tradeRequestId": trade_id}}
        url = f"{self.API_BASE}{self.API_REJECT_TRADE_OFFER}"
        try:
            self.http.post(url, json=payload, headers=self.headers)
            if emoji:
                self.http.post(
                    f"{self.API_BASE}{self.API_SEND_TRADE_REJECTION_EMOJI}",
                    json={"0": {"emoji": emoji, "tradeRequestId": trade_id}},
                    headers=self.headers,
                )
            elif note:
                self.http.post(
                    f"{self.API_BASE}{self.API_SEND_TRADE_REJECTION_EMOJI}",
                    json={"0": {"tradeRequestId": trade_id, "text": note}},
                    headers=self.headers,
                )
            return True
        except Exception as e:
            logging.error("Error rejecting trade: %s", e)
            return False

    def claim_lootbox(self, genre: str) -> bool:
        valid = ["pop", "hiphop", "kpop", "indie", "rnb", "rock", "electronic"]
        if genre not in valid:
            raise ValueError(f"Invalid genre. Choose from: {', '.join(valid)}")
        payload = {"0": {"lootboxId": "dailyFree", "genre": genre}}
        try:
            return self.http.post(
                f"{self.API_BASE}{self.API_CLAIM_LOOTBOX}",
                json=payload,
                headers=self.headers,
            ).ok
        except Exception as e:
            logging.error("Error claiming lootbox: %s", e)
            return False

    def claim_coins(self) -> bool:
        try:
            return self.http.post(
                f"{self.API_BASE}{self.API_CLAIM_COINS}", json={}, headers=self.headers
            ).ok
        except Exception as e:
            logging.error("Error claiming coins: %s", e)
            return False

    def fetch_open_trade_ids(self) -> List[str]:
        url = f"{self.API_BASE}{self.API_OPEN_TRADE_REQUESTS_OFFERS}"
        try:
            data = self.http.get(url, headers=self.headers).json()
            offers = data[1]["result"]["data"]

            song_ids = []
            for offer in offers:
                # Each offer has a "songs" list
                for song in offer.get("songs", []):
                    song_ids.append(song["id"])

            logging.info(f"Found {len(song_ids)} active trade offer(s)")
            return song_ids
        except Exception as e:
            logging.error("Error fetching open trades: %s", e)
            return []

    def fetch_quests(self, artist: Optional[str] = None) -> Dict:
        url = f"{self.API_BASE}{self.API_ARTIST_QUESTS}"
        try:
            data = self.http.get(url, headers=self.headers).json()
            quests = [
                q
                for item in data
                if "result" in item
                for q in item["result"]["data"]["quests"]
            ]
            if artist:
                filtered = [
                    q for q in quests if q["artist"]["name"].lower() == artist.lower()
                ]
                return (
                    {"quests": [q["current"] for q in filtered]}
                    if filtered
                    else {"message": "No quests found."}
                )
            return {
                "all_quests": [
                    {"artist": q["artist"], "current_quest": q["current"]}
                    for q in quests
                ]
            }
        except Exception as e:
            logging.error("Error fetching quests: %s", e)
            return {"error": str(e)}

    def search_song_details(self, song_name: str, artist_name: str, rarity_type: str):
        rarities = sorted(rarity_type.lower().replace(",", " ").split())
        valid = [
            "common",
            "uncommon",
            "rare",
            "shiny",
            "mystic",
            "exclusive",
            "rare shiny",
            "uncommon shiny",
            "common shiny",
        ]
        if " ".join(rarities) not in valid:
            return "Invalid rarity."
        query = {
            "0": {
                "query": f"{song_name} {artist_name}",
                "includeMine": False,
                "rarities": rarities,
            }
        }
        url = f"{self.API_BASE}{self.API_TRADE_OFFERS_SEARCH}&input={urllib.parse.quote(json.dumps(query))}"
        try:
            data = self.http.get(url, headers=self.headers).json()
            matches = []
            for trade in data[0]["result"]["data"].get("tradeOffers", []):
                for song in trade.get("songs", []):
                    is_shiny = "shiny" in rarities
                    base = [r for r in rarities if r != "shiny"]
                    type_ok = (
                        song.get("type", "").lower() == "shiny" if is_shiny else True
                    )
                    rarity_ok = all(r in song.get("rarity", "").lower() for r in base)
                    if (
                        song["name"].lower() == song_name.lower()
                        and song["artist"].lower() == artist_name.lower()
                        and type_ok
                        and rarity_ok
                    ):
                        entry = {
                            "song_name": song["name"],
                            "artist": song["artist"],
                            "image_url": song["imageUrl"],
                            "rarity": song["rarity"],
                            "type": song.get("type", ""),
                            "owner_id": song["ownerId"],
                            "owner_username": trade["user"]["username"],
                            "owner_trades_completed": trade["user"]["tradesCompleted"],
                        }
                        if "mystic" in rarities:
                            entry["sequence_label"] = song.get("sequenceLabel", "")
                        matches.append(entry)
            return matches or "No matches found."
        except Exception as e:
            logging.error("Search error: %s", e)
            return None

    def reroll_artist_quest(
        self, artist_id: str, rewarded_ad: bool = False
    ) -> Optional[Dict]:
        payload = {"0": {"artistId": artist_id, "rewardedAd": rewarded_ad}}
        try:
            resp = self.http.post(
                f"{self.API_BASE}{self.API_REROLL_ARTIST_QUEST}",
                json=payload,
                headers=self.headers,
            )
            return resp.json() if resp.ok else None
        except Exception as e:
            logging.error("Reroll failed: %s", e)
            return None

    def add_song_to_folder(self, song_id: str, folder_id: str) -> bool:
        payload = {"0": {"folderId": folder_id, "songIds": [song_id]}}
        try:
            return self.http.post(
                f"{self.API_BASE}{self.API_ADD_SONG_TO_FOLDER}",
                json=payload,
                headers=self.headers,
            ).ok
        except Exception as e:
            logging.error("Add to folder failed: %s", e)
            return False

    def remove_song_from_folder(self, song_id: str, folder_id: str) -> bool:
        payload = {"0": {"folderId": folder_id, "songIds": [song_id]}}
        try:
            return self.http.post(
                f"{self.API_BASE}{self.API_REMOVE_SONG_FROM_FOLDER}",
                json=payload,
                headers=self.headers,
            ).ok
        except Exception as e:
            logging.error("Remove from folder failed: %s", e)
            return False

    def close(self):
        self.http.close()
