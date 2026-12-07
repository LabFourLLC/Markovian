from __future__ import annotations

import asyncio

import pytest

from control_center.egress_proxy import EgressProxy, address_is_public, host_allowed


@pytest.mark.asyncio
async def test_egress_allowlist_and_private_address_denial() -> None:
    assert host_allowed("api.openai.com", {"api.openai.com"})
    assert host_allowed("router.huggingface.co", {"huggingface.co"})
    assert host_allowed("API.OpenAI.com.", {"api.openai.com"})
    assert not host_allowed("api.openai.com.evil.example", {"api.openai.com"})
    assert not host_allowed("metadata.google.internal", {"api.openai.com"})
    assert address_is_public("8.8.8.8")
    assert address_is_public("2606:4700:4700::1111")
    assert not address_is_public("169.254.169.254")
    assert not address_is_public("127.0.0.1")

    # Allowlisting the hostname must not bypass DNS/IP validation.
    proxy = EgressProxy(allowed_domains={"169.254.169.254"})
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


@pytest.mark.parametrize(
    "address",
    [
        "0.0.0.0",
        "10.0.0.1",
        "100.64.0.1",
        "127.0.0.1",
        "169.254.169.254",
        "172.16.0.1",
        "192.168.1.1",
        "192.0.2.1",
        "224.0.0.1",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:127.0.0.1",
        "64:ff9b::127.0.0.1",
        "64:ff9b::a9fe:a9fe",
    ],
)
def test_non_public_or_non_unicast_addresses_are_denied(address: str) -> None:
    assert not address_is_public(address)


def test_nat64_public_ipv4_remains_allowed() -> None:
    assert address_is_public("64:ff9b::808:808")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("host", "port"),
    [
        ("localhost", 443),
        ("127.0.0.1", 443),
        ("169.254.169.254", 80),
    ],
)
async def test_allowlisted_host_cannot_resolve_to_non_public_address(host: str, port: int) -> None:
    proxy = EgressProxy(allowed_domains={host})
    with pytest.raises(PermissionError, match="non-public"):
        await proxy._resolve_target(host, port)


@pytest.mark.asyncio
async def test_egress_proxy_rejects_disallowed_connect_port() -> None:
    proxy = EgressProxy(allowed_domains={"example.com"}, allowed_ports={443})
    with pytest.raises(PermissionError, match="port 22"):
        await proxy._resolve_target("example.com", 22)


@pytest.mark.asyncio
async def test_plain_http_proxy_request_cannot_reach_link_local_metadata() -> None:
    proxy = EgressProxy(allowed_domains={"169.254.169.254"})
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(
            b"GET http://169.254.169.254/latest/meta-data HTTP/1.1\r\nHost: 169.254.169.254\r\n\r\n"
        )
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
