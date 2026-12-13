"""Voice bridge MCP server (phase 1: visibility test).

stdio transport: stdout is the protocol channel. Log only to stderr / file.
"""
import logging
import sys
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP

LOG_FILE = Path(__file__).with_name("server.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"), logging.StreamHandler(sys.stderr)],
)
log = logging.getLogger("voice-bridge")

mcp = FastMCP("voice-bridge")


@mcp.tool()
def ping() -> str:
    """Check that the local voice bridge is reachable. Returns a fixed message and the current time."""
    now = datetime.now().strftime("%H:%M:%S")
    log.info("ping called")
    return f"Voice bridge is alive. Local time is {now}."


if __name__ == "__main__":
    log.info("starting voice-bridge (python %s)", sys.version.split()[0])
    mcp.run()  # stdio
