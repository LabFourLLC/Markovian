from __future__ import annotations

import asyncio

import pytest

from control_center.egress_proxy import EgressProxy, address_is_public, host_allowed


@pytest.mark.asyncio
async def test_egress_allowlist_and_private_address_denial() -> None:
    assert host_allowed("api.openai.com", {"api.openai.com"})
    assert host_allowed("router.huggingface.co", {"huggingface.co"})
    assert not host_allowed("api.openai.com.evil.example", {"api.openai.com"})
    assert not host_allowed("metadata.google.internal", {"api.openai.com"})
    assert address_is_public("8.8.8.8")
    assert not address_is_public("169.254.169.254")
    assert not address_is_public("127.0.0.1")

    proxy = EgressProxy(allowed_domains={"allowed.test"})
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"CONNECT 169.254.169.254:80 HTTP/1.1\r\nHost: metadata\r\n\r\n")
        await writer.drain()
        response = await reader.read(1024)
        assert b"403 Forbidden" in response
        writer.close()
        await writer.wait_closed()


@pytest.mark.asyncio
async def test_egress_proxy_tunnels_to_explicitly_allowed_private_host() -> None:
    async def upstream(reader, writer):
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()
        writer.close()

    upstream_server = await asyncio.start_server(upstream, "127.0.0.1", 0)
    upstream_port = upstream_server.sockets[0].getsockname()[1]
    proxy = EgressProxy(
        allowed_domains={"127.0.0.1"},
        allowed_private_hosts={"127.0.0.1"},
        allowed_ports={upstream_port},
    )
    proxy_server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    proxy_port = proxy_server.sockets[0].getsockname()[1]
    async with upstream_server, proxy_server:
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
        writer.write(f"CONNECT 127.0.0.1:{upstream_port} HTTP/1.1\r\nHost: test\r\n\r\n".encode())
        await writer.drain()
        response = b""
        while b"HTTP/1.1 200 OK" not in response:
            chunk = await asyncio.wait_for(reader.read(4096), timeout=2)
            if not chunk:
                break
            response += chunk
        assert b"200 Connection Established" in response
        assert b"HTTP/1.1 200 OK" in response
        writer.close()
        await writer.wait_closed()
