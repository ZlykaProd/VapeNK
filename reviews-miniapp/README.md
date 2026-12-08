# VapeZL Reviews Mini App

This feature branch adds an animated Telegram Mini App for reviews without touching the inventory bot on `main`.

Install Python dependencies from `reviews-miniapp/requirements.txt`, put your existing `reviews.db` locally in `reviews-miniapp/` (never commit it), and set a **newly regenerated** `BOT_TOKEN` in the environment. Start `python server.py` and `cloudflared tunnel --url http://127.0.0.1:8080`, then set `MINIAPP_URL` to the tunnel's public HTTPS address and run `python bot.py`.

Review data is displayed read-only. Signed Telegram `initData` is verified by the server before it returns reviews. The temporary Quick Tunnel address may change when restarted. Do not commit credentials or the SQLite database.
