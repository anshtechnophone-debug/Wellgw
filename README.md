# Wellgw — XYRON Giveaway Bot

Standalone Telegram activity-giveaway bot built with Aiogram 3, SQLite and Pillow.

## Features
- Owner-only giveaway creation: send the exact text "giveaway start" in a group where the bot is an administrator.
- Bot privately confirms the giveaway and sends the owner a ready-to-forward announcement with a Join Giveaway button.
- Users open the bot in DM, join @xyronschannel and the main community group, then verify membership.
- @Random_Group_Chatv is an optional bonus group. Verified giveaway participants who are members of it earn 1.2× points for messages they send in the main community group.
- Host-group scoring remains: normal message +0.5 points; reply +1.4 points.
- Messages in the main community group are scored against each active giveaway the sender has joined. Commands in the main community group, including /prize, are silently ignored.
- Leaderboards and individual /score and /rank cards are image-based. /prize only responds in the group hosting that giveaway (owner DM commands are also supported).
- SQLite persistence and duplicate-update protection.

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
- Add the bot to @Random_Group_Chatv as an administrator. This is required for reliable bonus-group membership checks.
- Set MAIN_GROUP_ID to the numeric ID of the main community group and BONUS_GROUP to @Random_Group_Chatv in .env.
- Set your numeric Telegram user ID in OWNER_ID.

## Workflow
1. Owner sends "giveaway start" in the group where the giveaway should run.
2. Bot creates the giveaway and privately sends the owner a confirmation and ready-to-forward announcement.
3. Owner forwards the announcement to that group and pins it.
4. Members tap JOIN GIVEAWAY, open the bot DM, join the required channel and main community, then verify.
5. Members of @Random_Group_Chatv earn 1.2× points for messages in the main community group. This bonus group is optional; it is not a condition for giveaway entry.
6. Use /prize in the giveaway's host group for its leaderboard. The bot ignores /prize and other commands in the main community group.

## Notes
- One active giveaway per host group; scores are scoped to each giveaway.
- Main-community messages can add points to every active giveaway that the sender has joined.
- Telegram inline button styles support blue (primary), green (success), and red (danger); exact appearance depends on the Telegram client/theme.
- Starting @xyronrobot is provided as a direct button; Telegram does not expose a reliable cross-bot check for whether a user has started another bot.
