"""
agents/healer.py  — Agent 3: HEALER
═════════════════════════════════════
Input  : TypeScript spec  tests/<test_name>.spec.ts
Output : Updated (healed) spec in-place  (same file, no new file)

Workflow
────────
1. Run the spec with `npx playwright test`.
2. If ALL tests pass  → done.
3. If errors exist    → send (spec + error log) to Claude → get fixed spec.
4. Overwrite the spec with the fix and go back to step 1.
5. Give up after HEALER_MAX_RETRIES attempts.
"""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import sys
from pathlib import Path

from config import HEALER_MAX_RETRIES
from utils.bedrock_llm import BedrockLLM

logger = logging.getLogger(__name__)

# ─── System prompt ─────────────────────────────────────────────────────────────

HEALER_SYSTEM = """You are an expert Playwright debugging engineer.
You will receive a failing TypeScript Playwright spec and its error output.

Your job: fix every error and return the corrected spec.

Rules:
- Output ONLY the corrected TypeScript code (no markdown fences, no explanation).
- Do not rename tests or describe blocks.
- Do not create new test files — fix the existing ones.
- Common fixes: wrong selectors, missing awaits, incorrect assertions,
  timing issues (use waitForSelector / toBeVisible instead of waitForTimeout),
  wrong locator strategies.
- If a selector is stale, replace it with a more robust one
  (getByRole, getByLabel, getByText, data-testid).
- Keep all original test intentions intact — only fix the implementation.
"""


# ─── Healer Agent ─────────────────────────────────────────────────────────────

class HealerAgent:

    def __init__(self):
        self.llm = BedrockLLM()

    async def run(self, spec_path: Path) -> bool:
        """
        Execute spec, heal on failure.
        Returns True if tests pass, False if max retries exhausted.
        """
        print(f"\n{'='*60}")
        print(f"🩹 HEALER  —  {spec_path.name}")
        print(f"{'='*60}")

        for attempt in range(1, HEALER_MAX_RETRIES + 1):
            print(f"\n  ▶  Run attempt {attempt}/{HEALER_MAX_RETRIES}")

            exit_code, stdout, stderr = _run_playwright(spec_path)

            if exit_code == 0:
                print("  ✅ All tests PASSED!")
                _print_output(stdout, stderr)
                return True

            print(f"  ❌ Tests FAILED (exit {exit_code})")
            _print_output(stdout, stderr)

            if attempt == HEALER_MAX_RETRIES:
                print("\n  ⚠️  Max retries reached — giving up.")
                return False

            # ── Ask Claude to heal the spec ────────────────────────────────────
            print(f"\n  🤖 Sending error to Claude for healing…")
            spec_code   = spec_path.read_text(encoding="utf-8")
            error_output = (stdout + "\n" + stderr).strip()

            fixed_spec = await self._heal(spec_code, error_output)

            if not fixed_spec.strip():
                print("  ⚠️  Claude returned empty response — skipping this attempt.")
                continue

            # ── Overwrite spec with fix (no new file) ─────────────────────────
            spec_path.write_text(fixed_spec, encoding="utf-8")
            print(f"  💾 Spec updated in-place → {spec_path}")

        return False

    async def _heal(self, spec_code: str, error_output: str) -> str:
        """Send spec + errors to Claude, get back fixed TypeScript."""

        prompt = f"""
The following Playwright TypeScript spec is failing.

── ERROR OUTPUT ────────────────────────────────────────────
{error_output[:6000]}
────────────────────────────────────────────────────────────

── CURRENT SPEC FILE ───────────────────────────────────────
{spec_code}
────────────────────────────────────────────────────────────

Fix every error. Output ONLY the corrected TypeScript code.
"""
        # Healer uses Claude in plain text mode (no browser tools needed)
        raw = self.llm.generate(prompt, HEALER_SYSTEM)
        return _strip_fences(raw)


# ─── Playwright Runner ────────────────────────────────────────────────────────

def _run_playwright(spec_path: Path) -> tuple[int, str, str]:
    """
    Run `npx playwright test <spec>` and return (exit_code, stdout, stderr).
    Uses --reporter=list for clean output.
    """
    cmd = [
        "npx", "playwright", "test",
        str(spec_path),
        "--reporter=list",
        "--timeout=30000",
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 1, "", "Playwright test run timed out after 300 s"
    except FileNotFoundError:
        return 1, "", "npx / playwright not found — run: npm install -g @playwright/test"


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:typescript|ts)?\s*\n", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n```\s*$", "", text)
    return text.strip()


def _print_output(stdout: str, stderr: str) -> None:
    if stdout.strip():
        print("\n  ── STDOUT ──")
        for line in stdout.strip().splitlines()[-40:]:   # last 40 lines
            print(f"  {line}")
    if stderr.strip():
        print("\n  ── STDERR ──")
        for line in stderr.strip().splitlines()[-20:]:
            print(f"  {line}")


# ─── Convenience function ─────────────────────────────────────────────────────

async def run_healer(spec_path: Path) -> bool:
    return await HealerAgent().run(spec_path)
