from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urlsplit

from control_center.config import get_settings

logger = logging.getLogger(__name__)

_NAT64_WELL_KNOWN = ipaddress.IPv6Network("64:ff9b::/96")


def parse_csv(value: str) -> set[str]:
    return {item.strip().lower().rstrip(".") for item in value.split(",") if item.strip()}


def host_allowed(host: str, allowed_domains: set[str]) -> bool:
    normalized = host.lower().rstrip(".")
    if "*" in allowed_domains:
        return True
    return any(
        normalized == domain or normalized.endswith(f".{domain}") for domain in allowed_domains
    )


def address_is_public(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    # Python marks multicast addresses as globally routable, but agents must
    # only connect to public unicast destinations.
    if not parsed.is_global or parsed.is_multicast:
        return False
    if isinstance(parsed, ipaddress.IPv6Address):
        embedded: ipaddress.IPv4Address | None = parsed.ipv4_mapped
        if embedded is None and parsed in _NAT64_WELL_KNOWN:
            embedded = ipaddress.IPv4Address(int(parsed) & 0xFFFFFFFF)
        if embedded is not None:
            return address_is_public(str(embedded))
    return True


class EgressProxy:
    def __init__(
        self,
        *,
        allowed_domains: set[str],
        allowed_private_hosts: set[str] | None = None,
        allowed_ports: set[int] | None = None,
    ) -> None:
        self.allowed_domains = allowed_domains
        self.allowed_private_hosts = allowed_private_hosts or set()
        self.allowed_ports = allowed_ports or {80, 443}

    async def _resolve_target(self, host: str, port: int) -> str:
        if port not in self.allowed_ports:
            raise PermissionError(f"port {port} is not allowed")
        if not host_allowed(host, self.allowed_domains):
            raise PermissionError(f"host {host} is not allowlisted")
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = [info[4][0] for info in infos]
        allow_private = host.lower().rstrip(".") in self.allowed_private_hosts
        for address in addresses:
            if address_is_public(address) or allow_private:
                return address
        raise PermissionError(f"host {host} resolves only to non-public addresses")

    @staticmethod
    async def _read_headers(reader: asyncio.StreamReader) -> bytes:
        return await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=30)

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            if not writer.is_closing():
                writer.close()

    async def _tunnel(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
        address: str,
        port: int,
    ) -> None:
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(address, port), timeout=15
            )
        except Exception:
            client_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            await client_writer.drain()
            client_writer.close()
            return
        client_writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await client_writer.drain()
        first = asyncio.create_task(self._pipe(client_reader, upstream_writer))
        second = asyncio.create_task(self._pipe(upstream_reader, client_writer))
        done, pending = await asyncio.wait({first, second}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            task.result() if not task.cancelled() else None
        if not client_writer.is_closing():
            client_writer.close()
        if not upstream_writer.is_closing():
            upstream_writer.close()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        try:
            header = await self._read_headers(reader)
            first_line = header.split(b"\r\n", 1)[0].decode("iso-8859-1")
            method, target, _version = first_line.split(" ", 2)
            if method.upper() == "CONNECT":
                host, _, raw_port = target.rpartition(":")
                if not host or not raw_port.isdigit():
                    raise ValueError("invalid CONNECT authority")
                port = int(raw_port)
                address = await self._resolve_target(host, port)
                logger.info("egress allow CONNECT %s:%s", host, port)
                await self._tunnel(reader, writer, address, port)
                return

            parsed = urlsplit(target)
            if parsed.scheme:
                host = parsed.hostname or ""
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
                path = parsed.path or "/"
                if parsed.query:
                    path += f"?{parsed.query}"
            else:
                host_header = next(
                    (
                        line.split(":", 1)[1].strip()
                        for line in header.decode("iso-8859-1").split("\r\n")[1:]
                        if line.lower().startswith("host:")
                    ),
                    "",
                )
                host, _, raw_port = host_header.partition(":")
                port = int(raw_port) if raw_port.isdigit() else 80
                path = target
            address = await self._resolve_target(host, port)
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(address, port), timeout=15
            )
            header_lines = header.decode("iso-8859-1").split("\r\n")
            forwarded = [f"{method} {path} HTTP/1.1"]
            for line in header_lines[1:]:
                if not line or line.lower().startswith(
                    ("proxy-connection:", "connection:", "keep-alive:")
                ):
                    continue
                forwarded.append(line)
            forwarded.append("Connection: close")
            upstream_writer.write(("\r\n".join(forwarded) + "\r\n\r\n").encode())
            await upstream_writer.drain()
            logger.info("egress allow HTTP %s:%s", host, port)
            await self._pipe(upstream_reader, writer)
            upstream_writer.close()
        except PermissionError as exc:
            logger.warning("egress deny peer=%s reason=%s", peer, exc)
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
        except Exception as exc:
            logger.warning("egress error peer=%s error=%s", peer, exc)
            writer.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
        finally:
            if not writer.is_closing():
                writer.close()


async def serve() -> None:
    settings = get_settings()
    proxy = EgressProxy(
        allowed_domains=parse_csv(settings.agent_egress_allowed_domains),
        allowed_private_hosts=parse_csv(settings.agent_egress_allow_private_hosts),
    )
    server = await asyncio.start_server(proxy.handle, "0.0.0.0", 3128)
    logger.info(
        "egress proxy listening on :3128 with %d allowed domains",
        len(proxy.allowed_domains),
    )
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(serve())
