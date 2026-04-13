"""
agents/generator.py  — Agent 2: GENERATOR
══════════════════════════════════════════
Input  : Markdown plan  plans/<test_name>.md
Output : TypeScript spec tests/<test_name>.spec.ts

Workflow
────────
1. Read the Markdown plan.
2. Open the real app in Playwright MCP and navigate each step from the plan
   to VERIFY that selectors exist and capture any live details.
3. Use Claude (Bedrock) to emit a complete, runnable Playwright TypeScript
   spec file that mirrors the plan's scenarios exactly.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from config import TESTS_DIR
from utils import BedrockLLM, browser_session

logger = logging.getLogger(__name__)

# ─── System prompt ─────────────────────────────────────────────────────────────

GENERATOR_SYSTEM = """You are a senior Playwright automation engineer.
You will receive a Markdown test plan and observations from a live browser session.

Your job: produce a single, complete, runnable TypeScript Playwright spec file.

Rules:
- Use @playwright/test (import {{ test, expect }} from '@playwright/test').
- Each Markdown scenario becomes one test() block.
- Use the exact selectors observed during browser exploration.
- Prefer: page.getByRole(), page.getByLabel(), page.getByText(), page.locator().
- Add waitFor / expect().toBeVisible() before interactions on dynamic elements.
- Add meaningful assertions (expect) after every action.
- Include a beforeEach that navigates to the base URL.
- Add a descriptive test.describe() wrapper.
- Do NOT use page.waitForTimeout() — use waitForSelector or expect instead.
- Output ONLY the TypeScript code — no markdown fences, no explanation text.

TypeScript spec skeleton:
```typescript
import {{ test, expect }} from '@playwright/test';

test.describe('<Feature Name>', () => {{

  test.beforeEach(async ({{ page }}) => {{
    await page.goto('<base_url>');
  }});

  test('<scenario name>', async ({{ page }}) => {{
    // steps
    await expect(page).toHaveTitle(/<pattern>/);
  }});

}});
```
"""


# ─── Generator Agent ──────────────────────────────────────────────────────────

class GeneratorAgent:

    def __init__(self):
        self.llm = BedrockLLM()

    async def run(self, plan_path: Path) -> Path:
        """
        Read *plan_path*, navigate the app to verify selectors,
        then generate and save a TypeScript spec.
        Returns the path to the saved spec.
        """
        print(f"\n{'='*60}")
        print(f"⚙️  GENERATOR  —  {plan_path.name}")
        print(f"{'='*60}")

        plan_text = plan_path.read_text(encoding="utf-8")
        test_name = plan_path.stem
        print(f"  Plan loaded ({len(plan_text)} chars)")

        # ── Build navigation + generation prompt ───────────────────────────────
        prompt = f"""
Below is the Markdown test plan produced by the Planner agent.

{plan_text}

──────────────────────────────────────────────────────
Your tasks (in order):

STEP 1 — NAVIGATE & VERIFY
Use Playwright browser tools to:
  • Open the application URL(s) listed in the plan.
  • Walk through every scenario step-by-step in the browser.
  • Take a screenshot after each major navigation or interaction.
  • Confirm that every selector / locator in the plan exists on the live page.
  • If a selector is wrong or missing, discover the correct one and note it.

STEP 2 — GENERATE SPEC
After your browser exploration, output a single TypeScript Playwright spec file
that covers ALL scenarios from the plan. Use the corrected selectors you observed.

Output ONLY the TypeScript code (no markdown fences, no extra commentary).
"""

        # ── Run agent with Playwright MCP ──────────────────────────────────────
        async with browser_session() as session:
            print("  🌐 Browser session open — navigating & verifying…")
            raw_output = await self.llm.run_agent(
                user_prompt   = prompt,
                system_prompt = GENERATOR_SYSTEM,
                mcp_session   = session,
            )

        # ── Strip accidental markdown fences ──────────────────────────────────
        spec_code = _strip_fences(raw_output)

        # ── Save spec ──────────────────────────────────────────────────────────
        spec_path = TESTS_DIR / f"{test_name}.spec.ts"
        spec_path.write_text(spec_code, encoding="utf-8")
        print(f"\n  ✅ Spec saved → {spec_path}")
        return spec_path


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _strip_fences(text: str) -> str:
    """Remove ```typescript / ``` fences if the model wrapped its output."""
    text = text.strip()
    # Remove opening fence
    text = re.sub(r"^```(?:typescript|ts)?\s*\n", "", text, flags=re.IGNORECASE)
    # Remove closing fence
    text = re.sub(r"\n```\s*$", "", text)
    return text.strip()


# ─── Convenience function ─────────────────────────────────────────────────────

async def run_generator(plan_path: Path) -> Path:
    return await GeneratorAgent().run(plan_path)
