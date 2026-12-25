# Volleyball kit price finder

## Try it (2 minutes)
    pip install -r requirements.txt
    python checker.py --demo      # open docs/index.html

## Add real products
1. Read the shop's terms first.
2. `python checker.py --test "PRODUCT LINK"` shows what the app can read there.
   `[]` means this shop is not supported yet.
3. Put the link, size (written as the shop writes it), target (delivered price for your quantity),
   shipping to Austria and free-shipping limit in `watchlist.json`. Check the shipping
   values on the shop's site; the 0 in the example is only a placeholder.
4. `python checker.py`

## Run it daily for free
1. Create a GitHub repository and upload everything, including the `.github` folder.
   A public repository allows free GitHub Pages, but everyone can see your watchlist.
2. Telegram: message @BotFather, send /newbot, copy the token. Send your new bot a message,
   then open https://api.telegram.org/bot<TOKEN>/getUpdates and copy the chat id.
3. Repository Settings > Secrets and variables > Actions: add TELEGRAM_TOKEN and TELEGRAM_CHAT_ID.
4. Settings > Pages: deploy from branch `main`, folder `/docs`.
5. Actions tab > Daily price check > Run workflow.
