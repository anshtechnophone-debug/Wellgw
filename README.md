# Wellgw — XYRON Giveaway Bot

Standalone Telegram activity-giveaway bot built with Aiogram 3, SQLite and Pillow.

## Features
- Owner-only giveaway creation: send the exact text "giveaway start" in a group where the bot is an administrator.
- Bot privately confirms the giveaway and sends the owner a ready-to-forward announcement with a Join Giveaway button.
- Users open the bot in DM, join @xyronschannel and the main community group, open @xyronrobot using the Start XYRON Bot button, then verify channel/group membership. Starting another bot cannot be independently verified through Telegram's Bot API.
- Only verified participants earn points in the group hosting that giveaway.
- Normal message: +0.5 points. Reply: +1.4 points.
- SQLite persistence and duplicate-update protection.
- Image leaderboard through /prize; image-based /score and /rank cards work in the hosting group (reply to a member's message to inspect them) and in the owner's DM.
- /giveaway, /endgiveaway and /help owner controls.

## Setup
1. Create a Telegram bot with BotFather and obtain its token.
2. Copy .env.example to .env; set BOT_TOKEN and OWNER_ID.
3. Install Python 3.10+ and dependencies: pip install -r requirements.txt.
4. Run: python3 main.py.

## Telegram setup
- Start the bot in private chat first, so it can DM the owner.
- Add the bot to each giveaway group and make it an administrator with permission to read and send messages.
- Ensure the bot receives all group messages (administrator status or disabled privacy mode).
- Add it as an administrator to @xyronschannel and the main community group for reliable membership checks.
- Set your numeric Telegram user ID in OWNER_ID.

## Workflow
1. Owner sends "giveaway start" in the group where the giveaway should run.
2. Bot creates the giveaway and privately sends the owner a confirmation and ready-to-forward announcement.
3. Owner forwards the announcement to the group and pins it.
4. Members tap Join Giveaway, open the bot DM, join the channel and main community, optionally open @xyronrobot, then verify channel/group membership.
5. Verified members earn points from messages in the hosting group.
6. Use /prize for the image leaderboard and /score or /rank for an image rank card. Reply to a participant's message with /score to inspect their card. The owner can use /endgiveaway in the host group or bot DM.

## Current version notes
- One active giveaway per group; scores are scoped to each giveaway.
- The leaderboard and individual /score and /rank cards are image-based.
- Starting @xyronrobot is provided as a direct button; Telegram does not expose a reliable cross-bot check for whether a user has started another bot.
