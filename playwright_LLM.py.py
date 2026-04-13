"""
Playwright MCP + Gemini Flash 2.5 Browser Agent
================================================
Uses Google Gemini 2.5 Flash as the LLM brain and Playwright MCP for browser control.
The agent reads your prompt, explores the web app, and performs actions autonomously.

Requirements:
    pip install google-genai mcp

Setup Playwright MCP server (Node.js required):
    npm install -g @playwright/mcp
    npx playwright install chromium

Usage:
    export GOOGLE_API_KEY="your-gemini-api-key"
    python playwright_gemini_agent.py
"""

import asyncio
import json
import os
from typing import Any

import google.generativeai as genai
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


# ─── Configuration ────────────────────────────────────────────────────────────

GEMINI_MODEL = "gemini-2.5-flash-lite"
MAX_OUTPUT_TOKENS = 4096

# Configure Gemini client with API key
genai.configure(api_key=os.environ.get("GOOGLE_API_KEY", "AIzaSyAMt3J0e2A2bKaiVdkvmD-lsMG98D2rRSc"))

SYSTEM_INSTRUCTION = """You are an expert browser automation agent powered by Playwright.
You have full control over a real web browser via Playwright MCP tools.

Your capabilities:
- Navigate to URLs
- Click elements (buttons, links, menus)
- Fill in forms and input fields
- Take screenshots to observe the page
- Extract and read page content
- Scroll, hover, and interact with dynamic UI
- Wait for elements to load

Workflow for every task:
1. START by taking a screenshot to see the current page state.
2. PLAN a sequence of steps to accomplish the user's goal.
3. EXECUTE each step using the available tools.
4. VERIFY each action by taking a screenshot after significant interactions.
5. REPORT findings and actions clearly when done.

Important rules:
- Always screenshot before and after major actions.
- If an action fails, try an alternative approach.
- Be descriptive so the user understands what you are doing.
- When the task is complete, summarize what you did and what you found.
"""


# ─── MCP → Gemini Tool Conversion ─────────────────────────────────────────────

def mcp_tools_to_gemini_tools(mcp_tools: list) -> list:
    """Convert MCP tool definitions into Gemini FunctionDeclaration objects."""
    declarations = []
    for tool in mcp_tools:
        # Build parameter schema compatible with Gemini
        input_schema = tool.inputSchema if hasattr(tool, "inputSchema") else {}
        raw_properties = input_schema.get("properties", {})
        required = input_schema.get("required", [])

        # Gemini needs a clean properties dict without additionalProperties etc.
        properties = {}
        for prop_name, prop_def in raw_properties.items():
            gemini_prop = {"type": prop_def.get("type", "string").upper()}
            if "description" in prop_def:
                gemini_prop["description"] = prop_def["description"]
            if prop_def.get("type") == "array" and "items" in prop_def:
                gemini_prop["items"] = {"type": prop_def["items"].get("type", "string").upper()}
            properties[prop_name] = gemini_prop

        func_decl = genai.protos.FunctionDeclaration(
            name=tool.name,
            description=tool.description or "",
            parameters=genai.protos.Schema(
                type=genai.protos.Type.OBJECT,
                properties={
                    k: genai.protos.Schema(**v) for k, v in properties.items()
                },
                required=required,
            ) if properties else None,
        )
        declarations.append(func_decl)

    return [genai.protos.Tool(function_declarations=declarations)]


# ─── Helper: Convert protobuf to plain Python types ──────────────────────────

def protobuf_to_dict(obj: Any) -> Any:
    """Recursively convert protobuf objects to plain Python types."""
    if isinstance(obj, dict):
        return {k: protobuf_to_dict(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [protobuf_to_dict(item) for item in obj]
    elif hasattr(obj, "__iter__") and hasattr(obj, "__class__"):
        # Handle protobuf repeated/map fields
        class_name = obj.__class__.__name__
        if "Composite" in class_name or "Repeated" in class_name:
            try:
                return [protobuf_to_dict(item) for item in obj]
            except TypeError:
                return str(obj)
    return obj


# ─── MCP Tool Execution ────────────────────────────────────────────────────────

async def call_mcp_tool(session: ClientSession, tool_name: str, tool_input: dict) -> str:
    """Execute an MCP Playwright tool and return the result as a string."""
    # Convert protobuf objects to plain Python types
    tool_input = protobuf_to_dict(tool_input)
    
    print(f"\n  🔧 Calling tool : {tool_name}")
    try:
        input_str = json.dumps(tool_input, indent=2)[:300]
    except (TypeError, ValueError):
        input_str = str(tool_input)[:300]
    print(f"     Input        : {input_str}")

    result = await session.call_tool(tool_name, tool_input)

    output_parts = []
    for content in result.content:
        if hasattr(content, "text"):
            output_parts.append(content.text)
        elif hasattr(content, "data"):
            output_parts.append(f"[Binary data: {len(content.data)} bytes — screenshot captured]")
        else:
            output_parts.append(str(content))

    output = "\n".join(output_parts)
    print(f"     Result       : {output[:200]}...")
    return output


# ─── Agentic Loop ─────────────────────────────────────────────────────────────

async def run_agent(session: ClientSession, user_prompt: str) -> None:
    """
    Main agentic loop using Gemini Flash 2.5:
    1. Fetch Playwright tools from MCP server.
    2. Send prompt + tools to Gemini.
    3. Execute any function calls Gemini requests.
    4. Feed results back to Gemini.
    5. Repeat until Gemini produces a final text response.
    """

    # ── Discover Playwright tools ──────────────────────────────────────────────
    print("\n📋 Fetching available Playwright MCP tools...")
    tools_response = await session.list_tools()
    gemini_tools = mcp_tools_to_gemini_tools(tools_response.tools)
    tool_names = [t.name for t in tools_response.tools]
    print(f"   Found {len(tool_names)} tools: {tool_names}\n")

    # ── Initialise Gemini model ────────────────────────────────────────────────
    model = genai.GenerativeModel(
        model_name=GEMINI_MODEL,
        system_instruction=SYSTEM_INSTRUCTION,
        tools=gemini_tools,
        generation_config=genai.GenerationConfig(
            max_output_tokens=MAX_OUTPUT_TOKENS,
            temperature=0.1,         # low temp for reliable tool calls
        ),
    )

    # Start a chat session (Gemini maintains history internally)
    chat = model.start_chat(enable_automatic_function_calling=False)

    print(f"🚀 Starting agent with prompt:\n   \"{user_prompt}\"\n")
    print("=" * 60)

    # Send the initial user message
    current_message = user_prompt
    iteration = 0
    max_iterations = 20  # safety cap

    while iteration < max_iterations:
        iteration += 1
        print(f"\n🔄 Agent iteration {iteration}")

        # ── Call Gemini ────────────────────────────────────────────────────────
        response = await asyncio.to_thread(chat.send_message, current_message)
        candidate = response.candidates[0]
        finish_reason = candidate.finish_reason.name  # e.g. "STOP", "MAX_TOKENS"

        print(f"   Finish reason: {finish_reason}")

        # ── Process response parts ─────────────────────────────────────────────
        function_calls: list[Any] = []

        for part in candidate.content.parts:
            if hasattr(part, "text") and part.text:
                print(f"\n💬 Gemini: {part.text}")
            if hasattr(part, "function_call") and part.function_call.name:
                function_calls.append(part.function_call)

        # ── If no function calls → agent is done ──────────────────────────────
        if not function_calls:
            print("\n✅ Agent finished — no more tool calls.")
            break

        # ── Execute all function calls ─────────────────────────────────────────
        tool_response_parts = []
        for fc in function_calls:
            tool_name  = fc.name
            tool_input = dict(fc.args)

            tool_output = await call_mcp_tool(session, tool_name, tool_input)

            # Build a FunctionResponse part for Gemini
            tool_response_parts.append(
                genai.protos.Part(
                    function_response=genai.protos.FunctionResponse(
                        name=tool_name,
                        response={"result": tool_output},
                    )
                )
            )

        # Feed tool results back as the next "message"
        current_message = tool_response_parts

    if iteration >= max_iterations:
        print("\n⚠️  Reached maximum iteration limit.")


# ─── Entry Point ──────────────────────────────────────────────────────────────

async def main() -> None:
    # ── Playwright MCP server ──────────────────────────────────────────────────
    # Remove --headless to watch the browser live on screen.
    server_params = StdioServerParameters(
        command="npx",
        args=["@playwright/mcp@latest",],
        env=None,
    )

    # ── Prompt — change this to any task! ─────────────────────────────────────
    USER_PROMPT = (
        "Goto the https://chatgpt.com/auth/login page, log in using the test credentials (email:genailab210@gmail.com, password:Test1234!), and take a screenshot of the logged-in homepage.    "
    )

    print("🌐 Playwright + Gemini Flash 2.5 Agent")
    print("=" * 60)
    print("Connecting to Playwright MCP server...")

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("✅ MCP session initialized.\n")
            await run_agent(session, USER_PROMPT)


if __name__ == "__main__":
    asyncio.run(main())