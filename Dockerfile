FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

LABEL io.modelcontextprotocol.server.name="org.toolbox24/mcp"

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN uv pip install --system ".[hosted]"

EXPOSE 8765
ENTRYPOINT ["toolbox24-mcp"]
CMD ["--transport", "stdio"]
