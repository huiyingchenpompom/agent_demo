"""Optional, read-only MCP adapter for local stdio clients."""
from mcp.server.fastmcp import FastMCP

from .catalog import lookup, warranty
from .retrieval import search

mcp = FastMCP("camera-aftercare")


@mcp.tool()
def find_device(serial: str) -> dict:
    """Find a synthetic camera by serial, for example CAM-1001."""
    return lookup(serial) or {"error": "unknown_device"}


@mcp.tool()
def read_manual(serial: str, question: str) -> list[dict]:
    """Search approved extracts for the registered model and firmware."""
    a = lookup(serial)
    if not a or not 0 < len(question) <= 360:
        return []
    return search(a["model"], a["version"], question)


@mcp.tool()
def check_warranty(serial: str) -> dict:
    """Read warranty information for a simulated device."""
    return warranty(serial) if lookup(serial) else {"error": "unknown_device"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
