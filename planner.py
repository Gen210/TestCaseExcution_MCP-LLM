"""
agents/planner.py  — Agent 1: PLANNER
══════════════════════════════════════
Input  : JSON file from  input/
Output : Markdown plan   plans/<test_name>.md

Workflow
────────
1. Read the JSON test-case definition.
2. Open the target application in a real browser via Playwright MCP.
3. Explore every URL / flow mentioned in the JSON.
4. Use Claude (Bedrock) to synthesise observations into a structured
   Markdown test plan that the Generator can consume.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from config import INPUT_DIR, PLANS_DIR
from utils import BedrockLLM, browser_session

logger = logging.getLogger(__name__)

# ─── System prompt ─────────────────────────────────────────────────────────────

PLANNER_SYSTEM = """You are a senior QA architect. Your job is to explore a live web
application using Playwright browser tools, then produce a rigorous Markdown test plan.

Exploration rules:
- Navigate to every URL listed in the test-case JSON.
- Take a screenshot at each page so you can see the real UI.
- Inspect page titles, headings, form fields, buttons, links, and error states.
- Note exact CSS selectors or visible text for every interactive element.
- If credentials are provided, perform the login flow and explore authenticated pages.

Output format (strict Markdown):
```
# Test Plan: <test_name>

## Overview
<One-paragraph description of what is being tested>

## Application URLs
| URL | Purpose |
|-----|---------|
| ... | ...     |

## Test Scenarios
### Scenario 1: <name>
**Pre-conditions:** ...
**Steps:**
1. Navigate to <url>
2. ...
**Expected Results:**
- ...
**Selectors / Locators:**
- `<selector>` — <description>

### Scenario 2: ...

## Test Data
| Field | Value |
|-------|-------|
| ...   | ...   |

## Edge Cases
- ...
```

Be exhaustive. Real selectors observed from the live app are mandatory.
"""


# ─── Planner Agent ─────────────────────────────────────────────────────────────

class PlannerAgent:

    def __init__(self):
        self.llm = BedrockLLM()

    async def run(self, json_file: Path) -> Path:
        """
        Read *json_file*, explore the app, save a Markdown plan.
        Returns the path to the saved plan.
        """
        print(f"\n{'='*60}")
        print(f"📋 PLANNER  —  {json_file.name}")
        print(f"{'='*60}")

        # ── 1. Load input JSON ─────────────────────────────────────────────────
        test_case = json.loads(json_file.read_text())
        test_name = test_case.get("test_name", json_file.stem)
        print(f"  Test case : {test_name}")
        print(f"  App URL   : {test_case.get('app_url', 'N/A')}")

        # ── 2. Build exploration prompt ────────────────────────────────────────
        prompt = f"""
Here is the test-case definition (JSON):
```json
{json.dumps(test_case, indent=2)}
```

Use the Playwright browser tools to:
1. Navigate to every URL in the JSON.
2. Take a screenshot of each page.
3. Inspect all visible elements — headings, forms, buttons, links.
4. If login credentials are provided, log in and explore authenticated pages.
5. Document exact selectors and user-visible text.

Then produce a complete Markdown test plan following the required format.
"""

        # ── 3. Run agent with Playwright MCP ──────────────────────────────────
        async with browser_session() as session:
            print("  🌐 Browser session open — exploring application…")
            plan_markdown = await self.llm.run_agent(
                user_prompt   = prompt,
                system_prompt = PLANNER_SYSTEM,
                mcp_session   = session,
            )

        # ── 4. Save plan ───────────────────────────────────────────────────────
        plan_path = PLANS_DIR / f"{test_name}.md"
        plan_path.write_text(plan_markdown, encoding="utf-8")
        print(f"\n  ✅ Plan saved → {plan_path}")
        return plan_path


# ─── Convenience function ─────────────────────────────────────────────────────

async def run_planner(json_file: Path) -> Path:
    return await PlannerAgent().run(json_file)
