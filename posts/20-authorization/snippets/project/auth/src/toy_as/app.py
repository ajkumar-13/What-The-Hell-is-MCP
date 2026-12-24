"""The toy authorisation server as a Starlette application. Post 20.

Mostly assembly. `create_auth_routes` returns the RFC 8414 metadata route,
`/authorize`, and `/token`, wired to the provider in `provider.py`. Two things
are added, because the SDK leaves them out and RFC 9207 asks for them: the
metadata announces that this server sends `iss`, and redirects that report an
error carry `iss` too. `/register` and `/revoke` are absent because
`ClientRegistrationOptions` and `RevocationOptions` both default to disabled and
nothing here enables them.

Read `provider.py`'s header before running this. It is a fixture.

## The issuer string, and why it is built in one place

`build_metadata` derives the authorisation and token endpoints from the issuer,
and the `iss` claim in every token comes from the same string. RFC 9207 issuer
comparison is exact string comparison, so the value has to survive the round trip
through pydantic's `AnyHttpUrl` unchanged. `issuer_for` below produces a
path-less issuer, which is the case where that round trip is least forgiving;
`tests/test_flow.py` asserts what actually comes back out of the metadata
document rather than assuming.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.middleware import Middleware
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mcp.server.auth.handlers.metadata import MetadataHandler
from mcp.server.auth.provider import construct_redirect_uri
from mcp.server.auth.routes import build_metadata, cors_middleware, create_auth_routes
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions

from .provider import DEMO_SIGNING_KEY, ToyAuthorizationServer, demo_client

#: The port the toy authorisation server listens on. Distinct from the resource
#: server's 8123 so that the two halves of post 20 can run side by side and the
#: URLs in a packet capture are unambiguous.
DEFAULT_AS_PORT = 9123


def issuer_for(port: int = DEFAULT_AS_PORT) -> str:
    """The issuer identifier, as a plain string, normalised exactly once.

    Loopback HTTP is allowed here only because `validate_issuer_url` in the SDK
    carves out `localhost`, `127.0.0.1`, and `[::1]` for exactly this. RFC 8414
    requires HTTPS everywhere else, and so does the MCP specification.

    ## The trailing slash, which cost this project a test failure

    The value is round-tripped through `AnyHttpUrl` on purpose. Pydantic
    normalises a path-less URL by appending a slash, so `http://127.0.0.1:9123`
    becomes `http://127.0.0.1:9123/`, while a URL that already has a path is
    left exactly as it was.

    That one byte matters. `build_metadata` publishes the issuer *after*
    pydantic has normalised it, and the first version of this file minted the
    `iss` claim from the raw string *before*. The published issuer and the
    issued `iss` therefore differed by a trailing slash, and RFC 9207 issuer
    comparison is exact string comparison with no normalisation, which post 20
    section 8 is explicit about. A correct client would have rejected every
    login at this server, and every test that compared a token against the
    same raw constant would have passed while it did.

    So there is one canonical form, it is the normalised one, and everything
    downstream reads it from here. The failure mode is worth internalising: it
    only appears when the issuer has no path, which is the common case.
    """
    return str(AnyHttpUrl(f"http://127.0.0.1:{port}"))


METADATA_PATH = "/.well-known/oauth-authorization-server"


def metadata_route(issuer: str) -> Route:
    """The SDK's metadata, plus the announcement that `iss` is sent.

    RFC 9207 section 2.3: a server that sends `iss` MUST announce it. A client
    that has read this refuses an answer without `iss`.
    """
    metadata = build_metadata(AnyHttpUrl(issuer), None, ClientRegistrationOptions(), RevocationOptions())
    metadata.authorization_response_iss_parameter_supported = True
    methods = ["GET", "OPTIONS"]
    return Route(METADATA_PATH, endpoint=cors_middleware(MetadataHandler(metadata).handle, methods), methods=methods)


class IssuerOnErrors:
    """Adds `iss` to the redirects of `/authorize` that do not carry it yet.

    The provider puts `iss` next to the code. A redirect that reports an error
    is built by the SDK, which does not know the parameter. A client that has
    read our announcement would have to reject it.
    """

    def __init__(self, app: ASGIApp, issuer: str) -> None:
        self.app = app
        self.issuer = issuer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def add_issuer(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                location = headers.get("location")
                if location is not None and "iss" not in parse_qs(urlparse(location).query):
                    headers["location"] = construct_redirect_uri(location, iss=self.issuer)
            await send(message)

        if scope["type"] == "http" and scope["path"] == "/authorize":
            await self.app(scope, receive, add_issuer)
        else:
            await self.app(scope, receive, send)


def build_app(
    *,
    port: int = DEFAULT_AS_PORT,
    signing_key: str = DEMO_SIGNING_KEY,
) -> Starlette:
    """Assemble the authorisation server and hang the provider off `app.state`.

    Tests reach the provider through `app.state.provider` to inspect issued
    codes without going around the HTTP surface, which is the only shortcut this
    fixture takes and it takes it in exactly one direction: reading.
    """
    issuer = issuer_for(port)
    provider = ToyAuthorizationServer(issuer=issuer, signing_key=signing_key)
    provider.add_client(demo_client())

    routes = create_auth_routes(provider=provider, issuer_url=AnyHttpUrl(issuer))
    routes = [metadata_route(issuer) if route.path == METADATA_PATH else route for route in routes]

    app = Starlette(routes=routes, middleware=[Middleware(IssuerOnErrors, issuer=issuer)])
    app.state.provider = provider
    app.state.issuer = issuer
    return app


__all__ = ["DEFAULT_AS_PORT", "build_app", "issuer_for"]
