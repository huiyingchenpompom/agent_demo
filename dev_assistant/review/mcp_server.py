"""Expose a preselected, completed review, never arbitrary paths or commands."""
import json
import os
from pathlib import Path
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("C++ review reader")


def read():
    path = Path(os.getenv("REVIEW_REPORT",".local/reviews/regression/result.json"))
    return json.loads(path.read_text("utf8"))


@mcp.tool()
def impact() -> dict:
    """Read the changed files and up to ten static impact paths."""
    r = read()
    return dict(head=r["head"],changed=r["changed"][:30],paths=r["graph"]["paths"][:10],
                warnings=r["warnings"])


@mcp.tool()
def test_result() -> dict:
    """Return model risk and the independent executable test verdict separately."""
    r = read()
    return dict(head=r["head"],risk=r["review"].get("risk"),verdict=r["tests"]["verdict"],
                cases=r["tests"]["cases"])


if __name__=="__main__":
    mcp.run(transport="stdio")
