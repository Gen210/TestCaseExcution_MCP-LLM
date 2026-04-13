"""
config.py — Central configuration for the E2E Agent System
"""
import os
from pathlib import Path

# ── Directories ───────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent
INPUT_DIR   = BASE_DIR / "input"        # JSON test-case definitions
PLANS_DIR   = BASE_DIR / "plans"        # Markdown test plans (Planner output)
TESTS_DIR   = BASE_DIR / "tests"        # TypeScript spec files (Generator output)

for d in [INPUT_DIR, PLANS_DIR, TESTS_DIR]:
    d.mkdir(exist_ok=True)

# ── AWS Bedrock ───────────────────────────────────────────────────────────────
AWS_REGION        = os.getenv("AWS_REGION", "us-east-1")
BEDROCK_MODEL_ID  = os.getenv(
    "BEDROCK_MODEL_ID",
    "us.anthropic.claude-3-5-sonnet-20241022-v2:0",   # cross-region inference
)
MAX_TOKENS = 8192

# ── Playwright MCP ────────────────────────────────────────────────────────────
MCP_COMMAND   = "npx"
MCP_ARGS      = ["@playwright/mcp@latest"]   # add "--headless" for headless mode
MCP_TIMEOUT   = 120                           # seconds per tool call

# ── Healer ────────────────────────────────────────────────────────────────────
HEALER_MAX_RETRIES = 3                        # how many fix attempts before giving up
