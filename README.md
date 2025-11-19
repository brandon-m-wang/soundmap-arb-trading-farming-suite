# Soundmap Bot Suite – Farming, Arbitrage & Asset Transfer Tools (2025)

A clean, reliable collection of Playwright-based automation scripts for **Soundmap**.

| Script               | Purpose                                                                                                                   | Example Command & Explanation                                                                                                                                                                           |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `soundmap_farmer.py` | **Passive farming** – runs 24/7, opens the app every few minutes, completes quests, claims daily rewards, spins, etc.     | `python soundmap_farmer.py accounts/main` <br>→ `accounts/main` = path to your account folder (contains `auth.json`, `owner_id.txt`, etc.)                                                              |
| `soundmap_trader.py` | **Smart arbitrage trader** – lists up to **MAX_OFFER × 8** songs and instantly accepts good deals (1:1 faves, 2:1, coins) | `python soundmap_trader.py accounts/main` <br>→ default: `MAX_OFFER = 24` → 3 offers (24 songs) <br>`python soundmap_trader.py accounts/main 48` <br>→ `48` = **MAX_OFFER** → 6 offers (48 songs total) |
| `soundmap_dumper.py` | **Bulk asset transfer** – offers **all** your songs + coins (8 per offer) to one specific user ID                         | `python soundmap_dumper.py accounts/source 664e8f1d9ab2c3d4e5f67890` <br>→ `accounts/source` = giving account <br>→ `664e8f1d9...` = target **user ID** (the account receiving everything)              |
| `soundmap_vacuum.py` | **Bulk accept-all** – instantly accepts every incoming trade (used with `soundmap_dumper.py` for fast transfers)          | `python soundmap_vacuum.py accounts/destination` <br>→ `accounts/destination` = receiving account that auto-accepts all offers                                                                          |

### Account Folder Structure (identical for all scripts)

```
accounts/
└── main/
    ├── owner_id.txt
    ├── auth.json              # Saved browser session
    ├── refresh_token.json     # Auto-generated
    ├── cf_cookies.json        # Auto-generated
    ├── description.txt        # Optional – custom trade note (used by trader.py)
    └── *.log                  # Auto-created log files
```

### Typical Asset Transfer Workflow

1. On the **source** account (the one giving away items):
   ```bash
   python soundmap_dumper.py accounts/source <destination_user_id>
   ```
2. On the **destination** account (the one receiving everything):
   ```bash
   python soundmap_vacuum.py accounts/destination
   ```

### Key Features

- Automatic Cloudflare bypass and solving
- Full session recovery on token revocation or network issues
- Human-like randomized delays
- Colored console output + detailed file logging
- Minimal, stable dependencies

### Setup & Installation

```bash

# 1. Install Python dependencies

pip install playwright colorlog requests urllib3

# 2. Install browser binaries

playwright install chromium

playwright install-deps   # (important on Linux – installs system dependencies)

```

> **Note**: If you're on Windows or macOS, `playwright install-deps` is usually not needed.

> On Linux (especially headless servers or WSL), it's required for fonts, audio, etc.

### First-Time Authentication (one time per account)

1. Open Soundmap in a normal Chrome/Chromium browser

2. Log in normally

3. Open DevTools → Application → Storage → Cookies → copy all cookies

4. Or easier: run any script once with `--headful` mode (if your `soundmap_playwright.py` supports it) and let it save `auth.json` + `cf_cookies.json` automatically

Once `auth.json` and `cf_cookies.json` exist in your account folder, all scripts will run **headlessly and forever** without manual login.

### Important Legal Notice

**This software is provided strictly for educational and personal testing purposes only.**

Any form of automation on Soundmap.dev **violates the official Terms of Service**.  
Using these tools on real accounts – even for moving assets between accounts you own – can result in **permanent bans** without warning.

The author and contributors are **not responsible** for any account suspensions, loss of progress, or other consequences that may arise from usage.

Please use only on test or disposable accounts and at your own risk.
