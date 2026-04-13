"""
main.py — E2E Agent Orchestrator
══════════════════════════════════
Runs the full pipeline for every JSON file found in input/:

  input/<test>.json
       │
       ▼
  [ PLANNER ]   → explores real app via Playwright MCP + Claude (Bedrock)
       │           saves structured plan
       ▼
  plans/<test>.md
       │
       ▼
  [ GENERATOR ] → navigates app to verify selectors, generates TypeScript spec
       │           saves runnable spec
       ▼
  tests/<test>.spec.ts
       │
       ▼
  [ HEALER ]    → runs spec, fixes failures with Claude, retries
       │
       ▼
  tests/<test>.spec.ts  (healed, in-place)


Usage:
    # Process ALL json files in input/
    python main.py

    # Process a specific json file
    python main.py --file input/login_test.json

    # Skip to generator (plan already exists)
    python main.py --skip-planner --file input/login_test.json

    # Skip planner + generator (spec already exists, only heal)
    python main.py --only-healer --file input/login_test.json
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from config import INPUT_DIR, PLANS_DIR, TESTS_DIR
from agents import run_planner, run_generator, run_healer

# ─── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level  = logging.INFO,
    format = "%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    stream = sys.stdout,
)
logger = logging.getLogger("main")


# ─── Pipeline ─────────────────────────────────────────────────────────────────

async def run_pipeline(
    json_file:     Path,
    skip_planner:  bool = False,
    skip_generator:bool = False,
    only_healer:   bool = False,
) -> None:

    test_name = json_file.stem
    print(f"\n{'█'*60}")
    print(f"  🚀  E2E PIPELINE  —  {test_name}")
    print(f"{'█'*60}")

    # ── PLANNER ───────────────────────────────────────────────────────────────
    if not (skip_planner or only_healer):
        plan_path = await run_planner(json_file)
    else:
        plan_path = PLANS_DIR / f"{test_name}.md"
        if not plan_path.exists():
            print(f"  ⚠️  Plan not found at {plan_path} — running planner anyway.")
            plan_path = await run_planner(json_file)
        else:
            print(f"  ⏩  Planner skipped — using existing plan: {plan_path}")

    # ── GENERATOR ─────────────────────────────────────────────────────────────
    if not (skip_generator or only_healer):
        spec_path = await run_generator(plan_path)
    else:
        spec_path = TESTS_DIR / f"{test_name}.spec.ts"
        if not spec_path.exists():
            print(f"  ⚠️  Spec not found at {spec_path} — running generator anyway.")
            spec_path = await run_generator(plan_path)
        else:
            print(f"  ⏩  Generator skipped — using existing spec: {spec_path}")

    # ── HEALER ────────────────────────────────────────────────────────────────
    passed = await run_healer(spec_path)

    # ── Summary ───────────────────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    status = "✅  PASSED" if passed else "❌  FAILED (exhausted retries)"
    print(f"  Pipeline result for [{test_name}]: {status}")
    print(f"  Plan : {plan_path}")
    print(f"  Spec : {spec_path}")
    print(f"{'─'*60}\n")


# ─── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="E2E AI Agent — Planner + Generator + Healer")
    p.add_argument("--file",           type=Path, help="Single JSON input file to process")
    p.add_argument("--skip-planner",   action="store_true", help="Reuse existing plan")
    p.add_argument("--skip-generator", action="store_true", help="Reuse existing spec")
    p.add_argument("--only-healer",    action="store_true", help="Only run the healer")
    return p.parse_args()


async def main() -> None:
    args = parse_args()

    # Collect JSON files to process
    if args.file:
        files = [args.file]
    else:
        files = sorted(INPUT_DIR.glob("*.json"))

    if not files:
        print(f"  ⚠️  No JSON files found in {INPUT_DIR}")
        print(f"       Create one — see input/sample_test.json for the schema.")
        return

    print(f"\n  Found {len(files)} test case(s): {[f.name for f in files]}")

    for json_file in files:
        await run_pipeline(
            json_file      = json_file,
            skip_planner   = args.skip_planner,
            skip_generator = args.skip_generator,
            only_healer    = args.only_healer,
        )


if __name__ == "__main__":
    asyncio.run(main())
