import json
import sys
from pathlib import Path

from tg_agent.mcp_client import MCPManager, load_mcp_config

SERVER = Path(__file__).with_name("echo_mcp_server.py")


def test_load_config(tmp_path):
    p = tmp_path / "mcp.json"
    p.write_text(json.dumps({"mcpServers": {"fs": {"command": "npx", "args": ["x"]}}}))
    assert load_mcp_config(p) == {"fs": {"command": "npx", "args": ["x"]}}


async def test_stdio_server_tools(ctx, tmp_path):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "echo": {"command": sys.executable, "args": [str(SERVER)]},
                    "broken": {"command": "definitely-not-a-real-binary"},
                    "off": {"command": "nope", "disabled": True},
                }
            }
        )
    )
    mgr = MCPManager()
    try:
        tools = {t.name: t for t in await mgr.load(cfg)}
        assert set(tools) == {"echo__add", "echo__shout"}
        assert tools["echo__add"].parameters["properties"].keys() == {"a", "b"}
        assert await tools["echo__add"].handler(ctx, {"a": 2, "b": 3}) == "5"
        assert await tools["echo__shout"].handler(ctx, {"text": "hi"}) == "HI"
    finally:
        await mgr.close()
