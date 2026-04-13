# E2E AI Agent System 🤖

Three-agent pipeline that **plans → generates → heals** Playwright tests fully autonomously using Claude (AWS Bedrock) + Playwright MCP.

```
input/<test>.json
      │
      ▼  explores real app
 ┌─────────┐
 │ PLANNER │  Claude + Playwright MCP  →  plans/<test>.md
 └─────────┘
      │
      ▼  navigates app to verify selectors
 ┌───────────┐
 │ GENERATOR │  Claude + Playwright MCP  →  tests/<test>.spec.ts
 └───────────┘
      │
      ▼  runs spec, fixes errors in-place
 ┌────────┐
 │ HEALER │  Claude (Bedrock only) + npx playwright test
 └────────┘
      │
      ▼
  PASS / FAIL
```

---

## Folder Structure

```
e2e_agent/
├── main.py                  # Orchestrator CLI
├── config.py                # All settings
├── playwright.config.ts     # Playwright TypeScript config
├── requirements.txt
│
├── agents/
│   ├── planner.py           # Agent 1 — explore app, create Markdown plan
│   ├── generator.py         # Agent 2 — navigate app, generate TS spec
│   └── healer.py            # Agent 3 — run spec, fix errors, retry
│
├── utils/
│   ├── bedrock_llm.py       # AWS Bedrock (Claude) wrapper + agentic loop
│   └── mcp_browser.py       # Playwright MCP session context manager
│
├── input/                   # ← Put your JSON test-case definitions here
│   └── sample_test.json
│
├── plans/                   # ← Planner writes Markdown plans here
└── tests/                   # ← Generator writes .spec.ts files here
```

---

## Prerequisites

| Tool | Install |
|------|---------|
| Python ≥ 3.10 | — |
| Node.js ≥ 18 | [nodejs.org](https://nodejs.org) |
| AWS CLI configured | `aws configure` |
| Bedrock model access | Enable in AWS Console → Bedrock → Model access |

---

## Setup

```bash
# 1. Python dependencies
pip install -r requirements.txt

# 2. Node.js dependencies
npm install -g @playwright/mcp
npm install -g @playwright/test
npx playwright install chromium

# 3. AWS credentials
aws configure
# or set env vars:
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_REGION=us-east-1

# 4. (Optional) Override Bedrock model
export BEDROCK_MODEL_ID=us.anthropic.claude-3-5-sonnet-20241022-v2:0
```

---

## Input JSON Schema

```json
{
  "test_name":   "login_flow",           // Used as file name for plan & spec
  "description": "Test login feature",
  "app_url":     "https://myapp.com/login",
  "base_url":    "https://myapp.com",

  "credentials": {                        // Optional — for authenticated flows
    "email":    "user@example.com",
    "password": "secret"
  },

  "flows": [
    {
      "name": "Happy Path Login",
      "steps": [
        "Navigate to login page",
        "Enter credentials",
        "Click Sign In"
      ],
      "expected_outcomes": [
        "Dashboard is visible",
        "Username shown in header"
      ]
    }
  ],

  "tags": ["smoke", "auth"]
}
```

---

## Usage

```bash
# Run full pipeline for ALL json files in input/
python main.py

# Run for a specific file
python main.py --file input/login_flow.json

# Skip planner (reuse existing plan)
python main.py --file input/login_flow.json --skip-planner

# Skip planner + generator (reuse existing spec, only heal)
python main.py --file input/login_flow.json --only-healer
```

---

## How Each Agent Works

### 🗂 Planner
1. Reads JSON test-case definition.
2. Opens the real application in a browser via Playwright MCP.
3. Takes screenshots, inspects every element on each page.
4. Logs in if credentials provided and explores authenticated pages.
5. Claude synthesises all observations into a structured Markdown plan with exact CSS selectors.

### ⚙️ Generator
1. Reads the Markdown plan.
2. Navigates the app again to **verify every selector** exists on the live page.
3. Corrects any selector that has changed since the plan was written.
4. Claude generates a complete, runnable TypeScript `*.spec.ts` file.

### 🩹 Healer
1. Runs `npx playwright test tests/<spec>.spec.ts`.
2. If tests pass → done ✅
3. If tests fail → sends (spec + error log) to Claude.
4. Claude returns a fixed spec; the file is **overwritten in-place** (no new files).
5. Retries up to `HEALER_MAX_RETRIES` times (default: 3).

---

## Configuration (`config.py`)

| Variable | Default | Description |
|----------|---------|-------------|
| `AWS_REGION` | `us-east-1` | AWS region for Bedrock |
| `BEDROCK_MODEL_ID` | `us.anthropic.claude-3-5-sonnet-20241022-v2:0` | Claude model |
| `MAX_TOKENS` | `8192` | Max tokens per LLM response |
| `MCP_ARGS` | `["@playwright/mcp@latest"]` | Add `"--headless"` for headless |
| `HEALER_MAX_RETRIES` | `3` | How many fix attempts before giving up |

---

## Outputs

After a successful run:

```
plans/login_flow.md          # Structured test plan (Markdown)
tests/login_flow.spec.ts     # Runnable Playwright TypeScript spec
playwright-report/           # HTML test report (after healer run)
```
