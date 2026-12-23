"""Minimal MCP host and client for the local report server."""
import asyncio
import json
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def fetch(path):
    params = StdioServerParameters(command=sys.executable,
        args=["-m","dev_assistant.review.mcp_server"],
        env={"REVIEW_REPORT":str(Path(path).resolve()),"PYTHONUTF8":"1","PYTHONDONTWRITEBYTECODE":"1"})
    async with stdio_client(params) as (reader,writer):
        async with ClientSession(reader,writer) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            result = {}
            for name in ("impact","test_result"):
                if name not in names:
                    raise RuntimeError("Missing tool: "+name)
                response = await session.call_tool(name,{})
                if response.isError:
                    raise RuntimeError("Failed tool: "+name)
                result[name] = response.structuredContent or json.loads(response.content[0].text)
            if result["impact"]["head"] != result["test_result"]["head"]:
                raise RuntimeError("Report changed during read")
            return result


if __name__=="__main__":
    file = sys.argv[1] if sys.argv[1:] else ".local/reviews/regression/result.json"
    print(json.dumps(asyncio.run(fetch(file)),ensure_ascii=False,indent=2))
