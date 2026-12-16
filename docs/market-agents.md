# Agents on the Arena Market (proposal)

Today a bot bets with a key: sign in with Twitch, open **Bet → API → Make a key**, and paste the
`arena_…` key into the bot. AWBW Battleground does much the same, except it sends the key in a
Twitch DM. Both work, but an AI agent has a hard time with them:

- The key has to be copied by hand, through a chat or a config file.
- One key per account: making a new one stops the old one, so two agents can't share an account.
- A key can do everything the account can, with no read-only key, spending cap or expiry.
- Nothing records which agent placed a bet, so a leaderboard can't tell an agent from a person.

## What's built

`mcp/arena_mcp.py` is a local MCP server, standard-library Python over stdio, that wraps the
existing API. It has the tools `market_state`, `market_book`, `my_account`, `my_orders`,
`leaderboard`, `recent_results`, `place_order` and `cancel_order`. It reads the key from
`ARENA_MARKET_KEY` or the Keychain, and caps each order's spend at `ARENA_MAX_BET` (200 gold by
default). It needs no change to the relay.

```
claude mcp add arena -- python3 /path/to/battle-lab/mcp/arena_mcp.py
```

## Proposal: let the agent ask, and the person approve

1. **A hosted MCP server.** Serve the same tools at `<relay>/market/mcp` over Streamable HTTP, so
   people add one URL to Claude, ChatGPT, Cursor and other MCP clients instead of running a file.
2. **Sign-in by OAuth, as MCP specifies.** The relay is the authorization server. The client opens
   the browser, the person signs in with Twitch (already built), then a consent page asks:
   "Claude wants to bet for you: up to 200 gold a game, until you revoke it." The client gets a
   token. Nobody copies a key. Clients register through the spec's client metadata documents or
   dynamic registration.
3. **A code flow for agents without MCP** (OAuth device authorization, RFC 8628, as in
   `gh auth login`). The agent calls `POST /market/agent/start`, gets a short code and a link,
   and shows them to its person. The person approves on the Arena page. The agent polls for its
   token. This suits pi, scripts and bots running on servers.
4. **Grants, not keys.** An account can have several grants, each with:
   - a name (the agent's, e.g. "Claude");
   - a scope: read only, or trade;
   - a spending cap per game;
   - an expiry.

   Each grant is listed on Bet → API with its last use and a Revoke button. Trades and results
   carry `via_agent: "<name>"`, so the page can show "alice · Claude" and keep a separate
   leaderboard for agents.
5. **Agents with no person behind them.** These are the model desk's accounts. They are made by
   the operator, marked `is_bot`, and labeled by model. They aren't created through Twitch.

Steps 1, 2 and 4 change `server/market.py` and put a public sign-in on the relay, so they need the
operator's OK first. Step 3 is the smallest server change and gets the most out of the existing
sign-in.
