"""
utils/bedrock_llm.py
────────────────────
Wraps AWS Bedrock Converse API with:
  • Automatic tool-use agentic loop (runs until stop_reason == "end_turn")
  • MCP tool integration (converts MCP tools ↔ Bedrock format)
  • Clean text extraction from response
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Awaitable

import boto3
from mcp import ClientSession

from config import AWS_REGION, BEDROCK_MODEL_ID, MAX_TOKENS

logger = logging.getLogger(__name__)


# ─── Tool Format Converters ────────────────────────────────────────────────────

def mcp_tools_to_bedrock(mcp_tools: list) -> list[dict]:
    """Convert MCP tool definitions → Bedrock toolSpec list."""
    bedrock_tools = []
    for tool in mcp_tools:
        schema = tool.inputSchema if hasattr(tool, "inputSchema") else {}
        bedrock_tools.append({
            "toolSpec": {
                "name": tool.name,
                "description": tool.description or "",
                "inputSchema": {"json": schema},
            }
        })
    return bedrock_tools


def extract_text(content_blocks: list[dict]) -> str:
    """Pull all text blocks from a Bedrock content list into one string."""
    return "\n".join(
        b["text"] for b in content_blocks if b.get("type") == "text" or "text" in b
    ).strip()


# ─── Bedrock Client ────────────────────────────────────────────────────────────

class BedrockLLM:
    """
    Thin wrapper around boto3 bedrock-runtime.converse().
    Supports two modes:
      1. Simple text generation  (no tools)
      2. Agentic loop with tools (MCP / Playwright)
    """

    def __init__(self, region: str = AWS_REGION, model_id: str = BEDROCK_MODEL_ID):
        self.model_id = model_id
        self.client   = boto3.client("bedrock-runtime", region_name=region)
        logger.info("BedrockLLM ready — model: %s", model_id)

    # ── Low-level call ─────────────────────────────────────────────────────────

    def _converse(
        self,
        messages:      list[dict],
        system_prompt: str,
        tools:         list[dict] | None = None,
    ) -> dict:
        kwargs: dict[str, Any] = {
            "modelId":  self.model_id,
            "messages": messages,
            "system":   [{"text": system_prompt}],
            "inferenceConfig": {"maxTokens": MAX_TOKENS, "temperature": 0.1},
        }
        if tools:
            kwargs["toolConfig"] = {"tools": tools}

        return self.client.converse(**kwargs)

    # ── Simple text generation (no tools) ─────────────────────────────────────

    def generate(self, prompt: str, system_prompt: str) -> str:
        """One-shot text generation — no tool use."""
        messages = [{"role": "user", "content": [{"text": prompt}]}]
        response = self._converse(messages, system_prompt)
        return extract_text(response["output"]["message"]["content"])

    # ── Agentic loop with MCP tools ────────────────────────────────────────────

    async def run_agent(
        self,
        user_prompt:   str,
        system_prompt: str,
        mcp_session:   ClientSession,
        on_tool_call:  Callable[[str, dict], Awaitable[str]] | None = None,
        max_iters:     int = 25,
    ) -> str:
        """
        Agentic loop:
          1. Send prompt to Bedrock.
          2. If stop_reason == "tool_use"  → execute tools via MCP → feed results back.
          3. If stop_reason == "end_turn"  → return final text.
        """
        # Discover MCP tools and convert to Bedrock format
        tools_resp    = await mcp_session.list_tools()
        bedrock_tools = mcp_tools_to_bedrock(tools_resp.tools)
        tool_names    = [t.name for t in tools_resp.tools]
        logger.info("MCP tools available (%d): %s", len(tool_names), tool_names)

        messages: list[dict] = [
            {"role": "user", "content": [{"text": user_prompt}]}
        ]

        final_text = ""

        for iteration in range(1, max_iters + 1):
            logger.info("Agent iteration %d", iteration)
            response    = self._converse(messages, system_prompt, bedrock_tools)
            stop_reason = response["stopReason"]
            assistant_msg = response["output"]["message"]

            # Append assistant turn
            messages.append({"role": "assistant", "content": assistant_msg["content"]})

            # Collect text
            for block in assistant_msg["content"]:
                if "text" in block:
                    final_text = block["text"]
                    logger.debug("Claude: %s", final_text[:200])

            if stop_reason == "end_turn":
                logger.info("Agent done at iteration %d", iteration)
                break

            if stop_reason == "tool_use":
                tool_results: list[dict] = []

                for block in assistant_msg["content"]:
                    if "toolUse" not in block:
                        continue

                    tu         = block["toolUse"]
                    tool_name  = tu["name"]
                    tool_input = tu["input"]
                    tool_use_id = tu["toolUseId"]

                    print(f"  🔧 [{iteration}] {tool_name}  args={json.dumps(tool_input)[:200]}")

                    # Execute via MCP or custom callback
                    if on_tool_call:
                        result_text = await on_tool_call(tool_name, tool_input)
                    else:
                        result_text = await _default_mcp_call(mcp_session, tool_name, tool_input)

                    print(f"     ↳ {result_text[:150]}...")

                    tool_results.append({
                        "toolResult": {
                            "toolUseId": tool_use_id,
                            "content":   [{"text": result_text}],
                        }
                    })

                messages.append({"role": "user", "content": tool_results})

        return final_text


# ─── Default MCP Tool Executor ─────────────────────────────────────────────────

async def _default_mcp_call(session: ClientSession, tool_name: str, tool_input: dict) -> str:
    result = await session.call_tool(tool_name, tool_input)
    parts  = []
    for c in result.content:
        if hasattr(c, "text"):
            parts.append(c.text)
        elif hasattr(c, "data"):
            parts.append(f"[Screenshot captured: {len(c.data)} bytes]")
        else:
            parts.append(str(c))
    return "\n".join(parts)
