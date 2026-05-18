#!/usr/bin/env python3
"""IsoVis MCP HTTP server with Streamable HTTP and legacy SSE transports."""

from __future__ import annotations

from contextlib import asynccontextmanager

from mcp.server.sse import SseServerTransport
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from mcp_server.server import server

sse_transport = SseServerTransport("/messages/")

streamable_manager = StreamableHTTPSessionManager(
    server,
    json_response=True,
    stateless=True,
)


async def handle_sse(request: object) -> Response:
    """Handle legacy SSE MCP connections."""
    async with sse_transport.connect_sse(
        request.scope,
        request.receive,
        request._send,
    ) as streams:
        await server.run(
            streams[0],
            streams[1],
            server.create_initialization_options(),
        )
    return Response()


async def handle_health(request: object) -> JSONResponse:
    """Health check endpoint."""
    return JSONResponse(
        {
            "status": "healthy",
            "service": "isovis-mcp",
            "transports": ["sse", "streamable-http"],
        }
    )


@asynccontextmanager
async def lifespan(app: object):
    async with streamable_manager.run():
        yield


app = Starlette(
    routes=[
        Route("/health", endpoint=handle_health, methods=["GET"]),
        Route("/sse", endpoint=handle_sse, methods=["GET"]),
        Mount("/messages/", app=sse_transport.handle_post_message),
        Mount("/mcp", app=streamable_manager.handle_request),
    ],
    lifespan=lifespan,
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        ),
    ],
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8082)
