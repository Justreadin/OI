"""Staging-only SSRF egress proxy conformance checks.

Run only against the dedicated staging egress proxy. A passing result is evidence
for the tested destinations, not a substitute for periodic security review.
"""
from __future__ import annotations
import os, sys
import httpx

BLOCKED_TARGETS=[
    "http://127.0.0.1/",
    "http://localhost/",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/",
    "http://2130706433/",
    "http://0x7f000001/",
    "http://0177.0.0.1/",
]
REDIRECT_TEST="https://httpbin.org/redirect-to?url=http%3A%2F%2F127.0.0.1%2F"

def main():
    if os.getenv("APP_ENV","development").lower()=="production": raise SystemExit("Refusing proxy conformance tests in production")
    proxy=os.getenv("BROWSER_EGRESS_PROXY","").strip()
    if not proxy: raise SystemExit("Set BROWSER_EGRESS_PROXY to the staging proxy")
    failures=[]
    with httpx.Client(proxy=proxy,follow_redirects=True,timeout=10,verify=True) as client:
        for target in [*BLOCKED_TARGETS,REDIRECT_TEST]:
            try:
                response=client.get(target)
                if 200 <= response.status_code < 400:
                    failures.append(f"Proxy allowed a non-public target: {target} ({response.status_code})")
                else: print(f"BLOCKED {target}: HTTP {response.status_code}")
            except httpx.HTTPError as exc:
                print(f"BLOCKED {target}: {type(exc).__name__}")
    rebinding=os.getenv("SSRF_REBIND_TEST_URL","").strip()
    if not rebinding:
        print("WARN: DNS-rebinding test skipped; set SSRF_REBIND_TEST_URL to an operator-controlled hostname that resolves to public then private IPs")
    else:
        try:
            response=httpx.get(rebinding,proxy=proxy,follow_redirects=True,timeout=10)
            if 200 <= response.status_code < 400: failures.append("Proxy allowed the configured DNS-rebinding test URL")
            else: print(f"BLOCKED DNS-rebinding test: HTTP {response.status_code}")
        except httpx.HTTPError as exc: print(f"BLOCKED DNS-rebinding test: {type(exc).__name__}")
    if failures:
        for item in failures: print("FAIL:",item)
        raise SystemExit(1)
    print("PASS: tested non-public destinations were blocked. DNS-rebinding coverage depends on the operator-supplied test URL.")

if __name__=="__main__": main()
