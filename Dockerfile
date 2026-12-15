FROM ghcr.io/astral-sh/uv:0.6.6-python3.12-bookworm-slim AS builder

WORKDIR /build
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src

RUN uv venv /opt/venv \
    && uv pip install --python /opt/venv/bin/python ".[hosted]"

FROM python:3.15-slim-bookworm AS runtime

LABEL io.modelcontextprotocol.server.name="org.toolbox24/mcp" \
      org.opencontainers.image.title="ToolBox24 MCP Server" \
      org.opencontainers.image.version="0.4.22" \
      org.opencontainers.image.url="https://www.toolbox24.org/mcp" \
      org.opencontainers.image.documentation="https://github.com/xhashanu/toolbox24-mcp#readme" \
      org.opencontainers.image.description="ISO 80000 & NIST SP 811 scientific unit converter, 78 Engineering Bridges, 97 calculators & 140k+ catalog MCP server" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/xhashanu/toolbox24-mcp"

RUN groupadd --gid 10001 mcpuser \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin mcpuser

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --from=builder /opt/venv /opt/venv

WORKDIR /home/mcpuser
USER mcpuser

EXPOSE 8765
ENTRYPOINT ["toolbox24-mcp"]
CMD ["--transport", "stdio"]
