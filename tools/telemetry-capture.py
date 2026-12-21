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
        --flow-detail 0 \
        > /var/tmp/darling-lol/mitm.log 2>&1 &
    # then in the guest env (exec-guest rewrite or run-riot-client export):
    export HTTPS_PROXY=http://127.0.0.1:9000 HTTP_PROXY=http://127.0.0.1:9000

The addon below writes every request/response whose host matches a telemetry endpoint
to build/telemetry-capture/<run>/ as individual JSON files (body) + a manifest line.
"""
import json
import os
import time
from mitmproxy import ctx, http

# Hosts whose traffic we care about. EKG is Riot's main telemetry pipeline;
# datadog/sentry carry the crash + RUM events that fingerprint the Mac.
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
)

OUT_DIR = os.environ.get(
    "TELEMETRY_CAPTURE_DIR",
    os.path.expanduser("~/darling-lol/build/telemetry-capture/phase-r"),
)


def _slug(host):
    return host.replace(":", "_").replace("/", "_")


def _write(kind, flow):
    os.makedirs(OUT_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%dT%H%M%S")
    req = flow.request
    host = req.host or "?"
    path = req.path or "/"
    name = f"{ts}_{kind}_{_slug(host)}{path.replace('/', '_')[:80]}.json"
    rec = {
        "ts": ts,
        "kind": kind,
        "method": req.method,
        "host": host,
        "path": path,
        "req_headers": dict(req.headers),
        "req_body": req.get_text(strict=False)[:200000],
    }
    if flow.response is not None:
        rec["status"] = flow.response.status_code
        rec["resp_headers"] = dict(flow.response.headers)
        rec["resp_body"] = flow.response.get_text(strict=False)[:200000]
    with open(os.path.join(OUT_DIR, name), "w") as f:
        json.dump(rec, f, indent=2)
    ctx.log.info(f"[capture] {kind} {host}{path} -> {name}")


class Capture:
    def response(self, flow):
        host = (flow.request.host or "").lower()
        if any(h in host for h in TELEMETRY_HOSTS):
            _write("http", flow)


addons = [Capture()]