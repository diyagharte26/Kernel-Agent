"""Outgoing connections to addresses people typed in: model endpoints, MCP servers, webhooks, hosts, mail servers.

Such an address is a way to make the engine talk to something its author cannot reach (server-side request
forgery). The check is made when an address is saved, for a clear message, and again for every connection at the
moment the name is resolved, so a DNS record that changes in between gains nothing.

Never reachable: cloud metadata services, link-local, multicast and unspecified addresses, and the engine's own port
and database. Private and loopback addresses are what an on-premises fleet consists of, so an organisation may use them when
it has ``private_network``; one that registered itself over open sign-up does not.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import httpcore
import httpx

METADATA = {"169.254.169.254", "fd00:ec2::254", "100.100.100.200", "168.63.129.16"}
OWN: set[tuple[str, int]] = set()             # (address, port) of the engine's own services on this machine


class AddressRefused(ValueError):
    pass


def check_ip(text: str, port: int, private: bool) -> None:
    ip = ipaddress.ip_address(text.split("%", 1)[0])
    ip = getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None) or ip
    if str(ip) in METADATA or ip.is_link_local or ip.is_multicast or ip.is_unspecified or (ip.is_reserved and not ip.is_private):
        raise AddressRefused(f"{text} is not an address the engine connects to")
    if ip.is_loopback and any(port == own for _, own in OWN) or (str(ip), port) in OWN:
        raise AddressRefused("That is the engine's own service")
    if not private and not ip.is_global:
        raise AddressRefused(f"{text} is a private address. This organisation may only connect to public ones; the "
                             "administrator of this installation can allow private addresses")


async def resolve(host: str, port: int, private: bool) -> list[str]:
    """The addresses behind a name, all of them checked."""
    host = host.strip("[]")
    try:
        found = [str(ipaddress.ip_address(host.split("%", 1)[0]))]
    except ValueError:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise OSError(f"{host} cannot be resolved: {exc}") from exc
        found = list(dict.fromkeys(str(info[4][0]) for info in infos))
    for address in found:
        check_ip(address, port, private)
    return found


async def check_url(url: str, private: bool = False) -> None:
    """Refuse a URL that points at a forbidden address. A name that does not resolve right now passes: it is
    checked again when it is used."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AddressRefused("The address must start with http:// or https://")
    if parts.username or parts.password:
        raise AddressRefused("Do not put a user name or password into the address")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise AddressRefused("The port in that address is not valid") from exc
    await check_host(parts.hostname, port, private)


async def check_host(host: str, port: int, private: bool = False) -> None:
    try:
        await resolve(host, port, private)
    except AddressRefused:
        raise
    except OSError:
        return


class _GuardedBackend(httpcore.AsyncNetworkBackend):
    """Opens connections to the addresses that were checked, not to the name, which could resolve differently a
    moment later. TLS still verifies the certificate against the name."""

    def __init__(self, inner: httpcore.AsyncNetworkBackend, private: bool):
        self._inner, self._private = inner, private

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            addresses = await resolve(host, port, self._private)
        except (AddressRefused, OSError) as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        error: Exception = httpcore.ConnectError("no address")
        for address in addresses:
            try:
                return await self._inner.connect_tcp(address, port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                error = exc
        raise error

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise httpcore.ConnectError("unix sockets are not used")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def client(private: bool = False, **options) -> httpx.AsyncClient:
    """An HTTP client for addresses that came from a person. It follows no redirects and uses no proxy from the
    environment: either would connect somewhere that was not checked."""
    if "transport" not in options:
        transport = httpx.AsyncHTTPTransport()
        pool = transport._pool                 # httpx offers no public way to set the backend of its connection pool
        pool._network_backend = _GuardedBackend(pool._network_backend, private)
        options["transport"] = transport
    return httpx.AsyncClient(trust_env=False, follow_redirects=False, **options)
