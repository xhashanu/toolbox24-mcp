FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

LABEL io.modelcontextprotocol.server.name="org.toolbox24/mcp"

RUN uv tool install toolbox24-mcp==0.1.0

ENTRYPOINT ["uv", "tool", "run", "toolbox24-mcp"]
