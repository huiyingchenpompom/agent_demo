import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def roundtrip():
    params = StdioServerParameters(command=sys.executable, args=["-m", "aftercare.mcp_server"])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert {t.name for t in tools.tools} == {"find_device", "read_manual", "check_warranty"}
            reply = await session.call_tool("read_manual", {"serial":"CAM-1001", "question":"黑屏"})
            assert not reply.isError and "G2-01" in str(reply.content)
            for name in ["find_device","check_warranty"]:
                result = await session.call_tool(name, {"serial":"CAM-1001"})
                assert not result.isError and result.content


def test_stdio():
    asyncio.run(asyncio.wait_for(roundtrip(), 40))
