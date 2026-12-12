# OI production ingress contract

OI must sit behind a trusted ingress/WAF. The application-level Redis limiter is
not a replacement for edge enforcement. For a Cloudflare deployment:

1. Proxy the application origin exclusively through Cloudflare; firewall the
   Railway origin so public traffic cannot bypass the edge.
2. Enable WAF managed rules and bot/rate protections for `/api/*`.
3. Apply per-IP and per-account limits to authentication, Gmail, browser and
   discovery routes. Apply stricter limits to upload endpoints.
4. Enforce `client_max_body_size 25m` (or the equivalent at the edge) and reject
   chunked bodies above the same cap before forwarding to Railway.
5. Set `TRUST_CLOUDFLARE_PROXY=true` only when origin bypass is blocked and
   Cloudflare is the only trusted ingress. Otherwise leave it false.
6. Preserve HTTPS, HSTS and the configured allowed-host list.

A minimal NGINX equivalent for a self-managed ingress is provided in
`nginx-oi.conf`. Adapt TLS, upstream and trusted proxy ranges to the deployment;
do not copy placeholder IP ranges into production.

Production startup requires Redis for distributed application-level counters.
The app fails closed with HTTP 503 if Redis is unavailable during protected
requests. `EDGE_RATE_LIMITING_VERIFIED=true` is an operator attestation that the
external ingress/WAF rules and origin lock-down have been tested; it is not
set automatically by OI.
