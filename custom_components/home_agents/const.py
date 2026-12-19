"""Constants for the Home Agents messenger."""

DOMAIN = "home_agents"
CONF_URL = "url"
CONF_TOKEN = "token"
DEFAULT_URL = "http://192.168.1.2:8780"
TIMEOUT_S = 30
CONVERSATION_PATH = "/ha/conversation"
STREAM_PATH = "/ha/conversation/stream"   # answer in pieces (NDJSON), used since v0.3.0
CHECK_PATH = "/ha/check"
SORRY = "Sorry, I can't reach the home brain right now. Please try again in a moment."
