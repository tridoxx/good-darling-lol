#!/usr/bin/env python3
"""Telemetry capture proxy for the Vanguard/UNSUPPORTED_THIRD_PARTY_TOOLS investigation.

Runs mitmproxy in front of the Riot telemetry endpoints so we can see EXACTLY what the
backend receives from a Darling-Mac session: EKG messages, datadog RUM, sentry events,
platform.riotgames.com calls, and the Vanguard session/Mvg payloads.

Phase R use (after iokitd rebuild + VGAB session/version patches are live):
    pip install --user mitmproxy            # one-time, no root
    # point the client at the proxy. Riot binaries read HTTPS_PROXY / the darling
    # network stack. Simplest: run mitmdump as a transparent-ish reverse proxy on
    # 127.0.0.1:9000 and set the guest env to route through it, OR capture at the
    # darlingserver NAT layer. For a first pass, SSLKEYLOGFILE + mitmproxy is enough:
    export SSLKEYLOGFILE=/var/tmp/darling-lol/sslkey.log
    mitmdump --listen-port 9000 --mode regular -s tools/telemetry-capture.py \
        --set ssl_insecure=true \
        --set flow_detail=2 \
        > /var/tmp/darling-lol/mitm.log 2>&1 &
    # then in the guest env (exec-guest rewrite or run-riot-client export):
    export HTTPS_PROXY=http://127.0.0.1:9000 HTTP_PROXY=http://127.0.0.1:9000

The addon below writes every request/response (ALL hosts, not just telemetry) to
build/telemetry-capture/<run>/ as individual JSON files (body) + a manifest line.
TLS failures, request headers, HTTP codes, and full URLs/queries are captured.
Secrets/tokens are redacted before writing.
"""
import json
import os
import re
import time
from mitmproxy import ctx, http

# Capture ALL hosts, not just telemetry. TELEMETRY_HOSTS is kept for reference/filtering
# but the addon now logs everything.
TELEMETRY_HOSTS = (
    "ekg.riotgames.com",
    "data.riotgames.com",
    "platform.riotgames.com",
    "clientconfig.rpg.riotgames.com",
    "openapi.rpg.riotgames.io",
    "datadoghq.com",
    "datad0g.com",
    "sentry.io",
    "o4.ingest.sentry.io",
    "browser-intake-datadoghq.com",
    "riotgames.com",
    "riotcdn.net",
    "sieve.rocks",
    "auth.riotgames.com",
)

OUT_DIR = os.environ.get(
    "TELEMETRY_CAPTURE_DIR",
    os.path.expanduser("~/darling-lol/build/telemetry-capture/phase-r"),
)

# Redact secrets/tokens before writing. Match common patterns: Bearer, token=*** key=***
REDACT_PATTERNS = [
    (re.compile(r'(Bearer\s+)[A-Za-z0-9\-._~+/]+={0,2}', re.I), r'\1[REDACTED]'),
    (re.compile(r'(token=)[A-Za-z0-9\-._~+/]+={0,2}', re.I), r'\1[REDACTED]'),
    (re.compile(r'(key=)[A-Za-z0-9\-._~+/]+={0,2}', re.I), r'\1[REDACTED]'),
    (re.compile(r'(password=)[^\s&]+', re.I), r'\1[REDACTED]'),
    (re.compile(r'(Authorization:\s*)[^\r\n]+', re.I), r'\1[REDACTED]'),
    (re.compile(r'(X-Api-Key:\s*)[^\r\n]+', re.I), r'\1[REDACTED]'),
]


def _redact(text):
    """Apply redaction patterns to text."""
    if not text:
        return text
    for pattern, replacement in REDACT_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _slug(host):
    return host.replace(":", "_").replace("/", "_")


def _write(kind, flow, error=None):
    os.makedirs(OUT_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%dT%H%M%S")
    req = getattr(flow, "request", None)
    host = (req.host if req else None) or "?"
    path = (req.path if req else None) or "/"
    name = f"{ts}_{kind}_{_slug(host)}{path.replace('/', '_')[:80]}.json"
    rec = {
        "ts": ts,
        "kind": kind,
        "method": req.method if req else "",
        "host": host,
        "path": path,
        "url": str(req.url) if req else "",
        "req_headers": {k: _redact(v) for k, v in req.headers.items()} if req else {},
        "req_body": _redact(req.get_text(strict=False)[:200000]) if req else "",
    }
    resp = getattr(flow, "response", None)
    if resp is not None:
        rec["status"] = resp.status_code
        rec["resp_headers"] = {k: _redact(v) for k, v in resp.headers.items()}
        rec["resp_body"] = _redact(resp.get_text(strict=False)[:200000])
    if error:
        rec["error"] = str(error)
    if getattr(flow, "error", None):
        rec["tls_error"] = str(flow.error)
    with open(os.path.join(OUT_DIR, name), "w") as f:
        json.dump(rec, f, indent=2)
    ctx.log.info(f"[capture] {kind} {host}{path} -> {name}")


class Capture:
    def request(self, flow):
        """Log every request (ALL hosts)."""
        _write("request", flow)

    def response(self, flow):
        """Log every response (ALL hosts), including HTTP codes and bodies."""
        _write("response", flow)

    def error(self, flow):
        """Log TLS/connection errors (tls_failed_client, cert failures, etc.)."""
        _write("error", flow, error=getattr(flow, "error", None))

    def tls_failed_client(self, data):
        """Log client-side TLS failures explicitly.

        mitmproxy >= 10 passes a ``tls.TlsData`` here (not a Flow): it has
        ``conn`` (a Connection with sni/peername/error/tls_version) but no
        ``request``/``response``. Handle both shapes defensively.
        """
        conn = getattr(data, "conn", None)
        if conn is None or not hasattr(conn, "peername"):
            # Unexpected shape: fall back to the generic writer.
            _write("tls_failed_client", data, error=getattr(data, "error", None))
            return
        os.makedirs(OUT_DIR, exist_ok=True)
        ts = time.strftime("%Y%m%dT%H%M%S")
        host = getattr(conn, "sni", None) or str(getattr(conn, "peername", "?"))
        rec = {
            "ts": ts,
            "kind": "tls_failed_client",
            "host": host,
            "peername": str(getattr(conn, "peername", "")),
            "tls_version": str(getattr(conn, "tls_version", "")),
            "error": str(getattr(conn, "error", None) or getattr(data, "error", "")),
        }
        name = f"{ts}_tls_failed_client_{_slug(host)}.json"
        with open(os.path.join(OUT_DIR, name), "w") as f:
            json.dump(rec, f, indent=2)
        ctx.log.info(f"[capture] tls_failed_client {host} -> {name}")


addons = [Capture()]