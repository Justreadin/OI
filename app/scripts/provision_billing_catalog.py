
"""Provision Vardinal's Paddle and Paystack subscription catalog.

Creates:
- Paddle: 2 products and 6 recurring prices with regional overrides.
- Paystack: 6 NGN recurring plans.

The script:
- Uses the existing authoritative Vardinal pricing catalogue.
- Uses provider sandbox/test environments by default.
- Persists created IDs in a local manifest after each operation.
- Can resume from an existing manifest.
- Requires explicit confirmation before creating live catalog entries.

Environment variables:
    PADDLE_API_KEY
    PADDLE_ENVIRONMENT=sandbox|production
    PAYSTACK_SECRET_KEY

Run:
    python scripts/provision_billing_catalog.py --dry-run

    python scripts/provision_billing_catalog.py

Live:
    python scripts/provision_billing_catalog.py --confirm-live
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))

from app.services.billing.catalog import (
    PRICING_VERSION,
    REGIONS,
)


PADDLE_COUNTRIES = {
    "GB": ["GB"],
    "EU": (
        "IE DE FR ES IT NL BE PT AT FI GR LU SK SI EE "
        "LV LT MT CY HR"
    ).split(),
    "BR": ["BR"],
    "ZA": ["ZA"],
    "IN": ["IN"],
}

CURRENCY_DECIMALS = {
    "USD": 2,
    "GBP": 2,
    "EUR": 2,
    "BRL": 2,
    "ZAR": 2,
    "INR": 2,
    "NGN": 2,
}
PADDLE_INTERVALS = {
    "monthly": {
        "interval": "month",
        "frequency": 1,
    },
    "quarterly": {
        "interval": "month",
        "frequency": 3,
    },
    "annual": {
        "interval": "year",
        "frequency": 1,
    },
}

PAYSTACK_INTERVALS = {
    "monthly": "monthly",
    "quarterly": "quarterly",
    "annual": "annually",
}

PADDLE_PRODUCTS = {
    "plus": {
        "name": "Vardinal Plus",
        "description": (
            "Vardinal Plus subscription. "
            "Access to the Plus plan and its included entitlements."
        ),
    },
    "pro": {
        "name": "Vardinal Pro",
        "description": (
            "Vardinal Pro subscription. "
            "Access to the Pro plan and its included entitlements."
        ),
    },
}


class ProvisioningError(RuntimeError):
    pass


def major_to_minor(amount, currency):
    """Convert a major-unit price to the provider's integer minor units."""

    decimals = CURRENCY_DECIMALS.get(currency)

    if decimals is None:
        raise ProvisioningError(
            f"Unsupported currency for provisioning: {currency}"
        )

    value = Decimal(str(amount)) * (10 ** decimals)

    if value != value.to_integral_value():
        raise ProvisioningError(
            f"Amount {amount} cannot be represented in {currency} minor units"
        )

    return int(value)


def request_json(
    *,
    base_url,
    path,
    method,
    token,
    payload=None,
    provider,
):
    """Perform an authenticated JSON API request."""

    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"

    body = None

    if payload is not None:
        body = json.dumps(payload).encode("utf-8")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    if provider == "paystack":
        headers["User-Agent"] = (
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/51.0.2704.103 Safari/537.36"
        )

    if provider == "paddle":
        headers["Paddle-Version"] = "1"

    request = Request(
        url,
        data=body,
        headers=headers,
        method=method,
    )

    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8")

    except HTTPError as exc:
        response_body = exc.read().decode(
            "utf-8",
            errors="replace",
        )

        raise ProvisioningError(
            f"{provider} API returned HTTP {exc.code}: "
            f"{response_body[:1500]}"
        ) from exc

    except URLError as exc:
        raise ProvisioningError(
            f"Unable to reach {provider}: {exc.reason}"
        ) from exc

    except TimeoutError as exc:
        raise ProvisioningError(
            f"{provider} API request timed out"
        ) from exc

    try:
        result = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise ProvisioningError(
            f"{provider} returned invalid JSON"
        ) from exc

    if provider == "paystack":
        if result.get("status") is not True:
            raise ProvisioningError(
                f"Paystack rejected the request: "
                f"{result.get('message', 'Unknown error')}"
            )

    return result


def default_manifest_path(environment):
    suffix = (
        "live"
        if environment == "production"
        else "sandbox"
    )

    return ROOT / f"billing_provider_catalog_{suffix}.json"


def load_manifest(path):
    if not path.exists():
        return {
            "pricing_version": PRICING_VERSION,
            "paddle": {
                "products": {},
                "prices": {},
            },
            "paystack": {
                "plans": {},
            },
        }

    try:
        data = json.loads(path.read_text(encoding="utf-8"))

    except (OSError, json.JSONDecodeError) as exc:
        raise ProvisioningError(
            f"Could not read manifest: {path}"
        ) from exc

    if data.get("pricing_version") != PRICING_VERSION:
        raise ProvisioningError(
            "Manifest pricing version does not match the current "
            f"catalogue. Expected {PRICING_VERSION}. "
            "Use a separate manifest for the new pricing version."
        )

    data.setdefault("paddle", {})
    data["paddle"].setdefault("products", {})
    data["paddle"].setdefault("prices", {})

    data.setdefault("paystack", {})
    data["paystack"].setdefault("plans", {})

    return data


def save_manifest(path, manifest):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary = path.with_suffix(
        path.suffix + ".tmp"
    )

    temporary.write_text(
        json.dumps(
            manifest,
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    temporary.replace(path)


def paddle_base_url(environment):
    if environment == "production":
        return "https://api.paddle.com"

    return "https://sandbox-api.paddle.com"


def create_paddle_product(
    *,
    api_key,
    environment,
    plan_id,
    definition,
):
    payload = {
        "name": definition["name"],
        "description": definition["description"],
        "tax_category": "saas",
        "custom_data": {
            "vardinal_catalog_key": (
                f"vardinal_{plan_id}_product"
            ),
            "pricing_version": PRICING_VERSION,
        },
    }

    result = request_json(
        base_url=paddle_base_url(environment),
        path="/products",
        method="POST",
        token=api_key,
        payload=payload,
        provider="paddle",
    )

    product_id = (
        result.get("data", {}).get("id")
    )

    if not product_id:
        raise ProvisioningError(
            f"Paddle did not return a product ID for {plan_id}"
        )

    return product_id


def paddle_price_payload(
    *,
    product_id,
    plan_id,
    interval,
):
    """Build one Paddle price with all regional fixed-price overrides."""

    base_region = REGIONS["US"]

    base_amount = base_region[plan_id][interval]

    overrides = []

    for region_code, country_codes in PADDLE_COUNTRIES.items():
        region = REGIONS[region_code]

        amount = region[plan_id][interval]
        currency = region["currency"]

        overrides.append({
            "country_codes": country_codes,
            "unit_price": {
                "amount": str(
                    major_to_minor(amount, currency)
                ),
                "currency_code": currency,
            },
        })

    return {
        "product_id": product_id,
        "description": (
            f"Vardinal {plan_id.title()} "
            f"{interval} subscription "
            f"{PRICING_VERSION}"
        ),
        "name": (
            f"{interval.title()} subscription"
        ),
        "billing_cycle": PADDLE_INTERVALS[interval],
        "unit_price": {
            "amount": str(
                major_to_minor(
                    base_amount,
                    base_region["currency"],
                )
            ),
            "currency_code": base_region["currency"],
        },
        "unit_price_overrides": overrides,
        "tax_mode": "account_setting",
        "custom_data": {
            "vardinal_catalog_key": (
                f"vardinal_{plan_id}_{interval}"
            ),
            "plan_id": plan_id,
            "billing_interval": interval,
            "pricing_version": PRICING_VERSION,
        },
    }


def create_paddle_price(
    *,
    api_key,
    environment,
    product_id,
    plan_id,
    interval,
):
    payload = paddle_price_payload(
        product_id=product_id,
        plan_id=plan_id,
        interval=interval,
    )

    result = request_json(
        base_url=paddle_base_url(environment),
        path="/prices",
        method="POST",
        token=api_key,
        payload=payload,
        provider="paddle",
    )

    price_id = (
        result.get("data", {}).get("id")
    )

    if not price_id:
        raise ProvisioningError(
            f"Paddle did not return a price ID for "
            f"{plan_id}/{interval}"
        )

    return price_id


def create_paystack_plan(
    *,
    secret_key,
    plan_id,
    interval,
):
    region = REGIONS["NG"]

    amount = region[plan_id][interval]

    amount_minor = major_to_minor(
        amount,
        "NGN",
    )

    name = (
        f"Vardinal {plan_id.title()} "
        f"{interval.title()} "
        f"{PRICING_VERSION}"
    )

    payload = {
        "name": name,
        "description": (
            f"Vardinal {plan_id.title()} "
            f"{interval} subscription. "
            f"Pricing version: {PRICING_VERSION}."
        ),
        "amount": amount_minor,
        "currency": "NGN",
        "interval": PAYSTACK_INTERVALS[interval],
        "send_invoices": False,
        "send_sms": False,
    }

    result = request_json(
        base_url="https://api.paystack.co",
        path="/plan",
        method="POST",
        token=secret_key,
        payload=payload,
        provider="paystack",
    )

    plan_code = (
        result.get("data", {}).get("plan_code")
    )

    if not plan_code:
        raise ProvisioningError(
            f"Paystack did not return a plan code for "
            f"{plan_id}/{interval}"
        )

    return plan_code


def print_environment_mapping(manifest):
    print("\nProvider ID environment mapping")
    print("--------------------------------")

    for plan_id in ("plus", "pro"):
        product_id = (
            manifest["paddle"]["products"].get(plan_id)
        )

        if product_id:
            print(
                f"PADDLE_PRODUCT_{plan_id.upper()}={product_id}"
            )

        for interval in PAYSTACK_INTERVALS:
            key = f"{plan_id}_{interval}"

            paddle_id = (
                manifest["paddle"]["prices"].get(key)
            )

            paystack_id = (
                manifest["paystack"]["plans"].get(key)
            )

            if paddle_id:
                print(
                    f"PADDLE_PRICE_{plan_id.upper()}_"
                    f"{interval.upper()}={paddle_id}"
                )

            if paystack_id:
                print(
                    f"PAYSTACK_PLAN_{plan_id.upper()}_"
                    f"{interval.upper()}={paystack_id}"
                )


def print_dry_run():
    print("Vardinal billing catalog provisioning")
    print(f"Pricing version: {PRICING_VERSION}")

    print("\nPaddle:")
    print("- 2 products: Plus and Pro")
    print("- 6 recurring prices")
    print("- Base currency: USD")
    print("- Regional overrides: GBP, EUR, BRL, ZAR, INR")
    print("- Sandbox API")

    print("\nPaystack:")
    print("- 6 recurring plans")
    print("- Currency: NGN")
    print("- Amounts expressed in kobo")
    print("- Test secret key")

    for plan_id in ("plus", "pro"):
        print(f"\n{plan_id.title()}")

        for interval in PAYSTACK_INTERVALS:
            print(
                f"  {interval}: "
                f"NGN {REGIONS['NG'][plan_id][interval]:,}"
            )

    print("\nNo provider resources were created.")


def main():
    parser = argparse.ArgumentParser(
        description="Provision Vardinal payment provider catalogs"
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned catalog without calling providers",
    )

    parser.add_argument(
        "--confirm-live",
        action="store_true",
        help="Explicitly allow production catalog creation",
    )

    parser.add_argument(
        "--skip-paddle",
        action="store_true",
        help="Do not provision Paddle resources",
    )

    parser.add_argument(
        "--skip-paystack",
        action="store_true",
        help="Do not provision Paystack resources",
    )

    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Override the local provider ID manifest path",
    )

    args = parser.parse_args()

    if args.dry_run:
        print_dry_run()
        return

    paddle_environment = os.getenv(
        "PADDLE_ENVIRONMENT",
        "sandbox",
    ).strip().lower()

    if paddle_environment not in {
        "sandbox",
        "production",
    }:
        raise ProvisioningError(
            "PADDLE_ENVIRONMENT must be sandbox or production"
        )

    paddle_key = os.getenv(
        "PADDLE_API_KEY",
        "",
    ).strip()

    paystack_key = os.getenv(
        "PAYSTACK_SECRET_KEY",
        "",
    ).strip()

    if not args.skip_paddle and not paddle_key:
        raise ProvisioningError(
            "PADDLE_API_KEY is required"
        )

    if not args.skip_paystack and not paystack_key:
        raise ProvisioningError(
            "PAYSTACK_SECRET_KEY is required"
        )

    live_mode = (
        paddle_environment == "production"
        or paystack_key.startswith("sk_live_")
    )

    if live_mode and not args.confirm_live:
        raise ProvisioningError(
            "Live provider credentials detected. "
            "Pass --confirm-live only when you intend to "
            "create production billing resources."
        )

    if (
        not args.skip_paystack
        and not paystack_key.startswith(("sk_test_", "sk_live_"))
    ):
        raise ProvisioningError(
            "PAYSTACK_SECRET_KEY must be a Paystack test or live secret key"
        )

    manifest_path = (
        args.manifest
        or default_manifest_path(paddle_environment)
    )

    manifest = load_manifest(manifest_path)

    print(
        f"Provisioning Vardinal catalog "
        f"{PRICING_VERSION}"
    )

    print(
        f"Manifest: {manifest_path}"
    )

    if not args.skip_paddle:

        print("\nProvisioning Paddle catalog...")

        for plan_id, definition in PADDLE_PRODUCTS.items():

            existing = (
                manifest["paddle"]["products"].get(plan_id)
            )

            if existing:
                product_id = existing

                print(
                    f"Paddle product {plan_id}: "
                    f"already recorded ({product_id})"
                )

            else:
                product_id = create_paddle_product(
                    api_key=paddle_key,
                    environment=paddle_environment,
                    plan_id=plan_id,
                    definition=definition,
                )

                manifest["paddle"]["products"][plan_id] = (
                    product_id
                )

                save_manifest(
                    manifest_path,
                    manifest,
                )

                print(
                    f"Created Paddle product {plan_id}: "
                    f"{product_id}"
                )

            for interval in PAYSTACK_INTERVALS:

                key = f"{plan_id}_{interval}"

                existing_price = (
                    manifest["paddle"]["prices"].get(key)
                )

                if existing_price:
                    print(
                        f"Paddle price {key}: "
                        f"already recorded ({existing_price})"
                    )

                    continue

                price_id = create_paddle_price(
                    api_key=paddle_key,
                    environment=paddle_environment,
                    product_id=product_id,
                    plan_id=plan_id,
                    interval=interval,
                )

                manifest["paddle"]["prices"][key] = (
                    price_id
                )

                save_manifest(
                    manifest_path,
                    manifest,
                )

                print(
                    f"Created Paddle price {key}: "
                    f"{price_id}"
                )

    if not args.skip_paystack:

        print("\nProvisioning Paystack plans...")

        for plan_id in ("plus", "pro"):

            for interval in PAYSTACK_INTERVALS:

                key = f"{plan_id}_{interval}"

                existing = (
                    manifest["paystack"]["plans"].get(key)
                )

                if existing:
                    print(
                        f"Paystack plan {key}: "
                        f"already recorded ({existing})"
                    )

                    continue

                plan_code = create_paystack_plan(
                    secret_key=paystack_key,
                    plan_id=plan_id,
                    interval=interval,
                )

                manifest["paystack"]["plans"][key] = (
                    plan_code
                )

                save_manifest(
                    manifest_path,
                    manifest,
                )

                print(
                    f"Created Paystack plan {key}: "
                    f"{plan_code}"
                )

    save_manifest(
        manifest_path,
        manifest,
    )

    print("\nCatalog provisioning completed.")

    print_environment_mapping(manifest)

    print(
        "\nKeep the generated manifest private to your deployment "
        "environment. It contains provider identifiers, not secrets."
    )


if __name__ == "__main__":
    try:
        main()

    except ProvisioningError as exc:
        print(
            f"\nProvisioning failed: {exc}",
            file=sys.stderr,
        )

        sys.exit(1)
