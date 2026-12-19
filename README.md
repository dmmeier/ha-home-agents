# Home Agents (Home Assistant messenger)

A tiny Home Assistant integration that acts as a **conversation agent** but doesn't think for
itself: it passes what was said to an external "router" service and returns the router's
answer, which Home Assistant then speaks.

It is the HA half of a private family agent system; the router (all the logic, models,
permissions and traces) lives elsewhere. Small on purpose: ~190 lines you can read in minutes.

## What it sends, and where
- Only to the router address you configure, with `Authorization: Bearer <token>`.
- Payload: `query` (the text), `conversation_id`, `device_id`, `device_name`, `area`, `language`.
- Expects `{"output": "<answer>", "continue": true|false}`. `continue` (optional) says whether
  the speaker keeps listening for a follow-up without the wake word; without it HA decides
  (it listens on after a question). On any problem it says a friendly "sorry" instead.
- It gives the router **no way to control Home Assistant** (no tools, no HA API).
- It also offers `GET /ha/check` (with the token) so the setup form can verify the token.

## Install (Home Assistant 2026.12+)
Settings → Marketplace → *Add from link* → `https://github.com/dmmeier/ha-home-agents`,
install, restart HA. Then Settings → Devices & services → Add integration → **Home Agents**:
router address and token. Choose "Home Agents router" as the conversation agent of a voice
assistant (Settings → Voice assistants).

## Tests
`uv sync && uv run pytest` runs the integration inside a real (test) Home Assistant.
