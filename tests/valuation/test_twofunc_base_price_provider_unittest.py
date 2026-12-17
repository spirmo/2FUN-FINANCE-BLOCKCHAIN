import unittest
from unittest.mock import patch
from decimal import Decimal, localcontext

from financial_core.contracts.valuation import ValuationRequest
from financial_core.valuation.twofunc_base_price_provider import (
    TwofuncBasePriceProvider,
)


class TwofuncBasePriceProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = TwofuncBasePriceProvider()

    def make_request(
        self,
        asset="2FUNC",
        quote_asset="USD",
        timestamp="2026-11-13T00:00:00Z",
    ):
        return ValuationRequest(
            asset=asset,
            quote_asset=quote_asset,
            timestamp=timestamp,
            metadata={},
        )

    def test_returns_approved_base_price_at_high_decimal_precision(self):
        policy = dict(self.provider._load_policy())
        policy["base_price_numerator"] = "7"
        policy["base_price_denominator"] = "13"

        with patch.object(self.provider, "_load_policy", return_value=policy):
            result = self.provider.get_value(self.make_request())

        with localcontext() as context:
            context.prec = self.provider.DECIMAL_PRECISION
            expected = Decimal(7) / Decimal(13)

        self.assertEqual(result.price, str(expected))
        self.assertEqual(result.asset, "2FUNC")
        self.assertEqual(result.quote_asset, "USD")
        self.assertEqual(result.source, "APPROVED_BASE_PRICE_POLICY")
        self.assertEqual(result.timestamp, "2026-11-13T00:00:00Z")

    def test_preserves_exact_ratio_and_distinguishes_base_from_market_price(self):
        policy = dict(self.provider._load_policy())
        policy["base_price_numerator"] = "7"
        policy["base_price_denominator"] = "13"

        with patch.object(self.provider, "_load_policy", return_value=policy):
            result = self.provider.get_value(self.make_request())

        self.assertEqual(result.metadata["base_price_numerator"], "7")
        self.assertEqual(result.metadata["base_price_denominator"], "13")
        self.assertEqual(result.metadata["price_type"], "APPROVED_BASE_PRICE")
        self.assertEqual(result.metadata["valuation_mode"], "BASE_PRICE_MODE")
        self.assertFalse(result.metadata["market_price_available"])
        self.assertFalse(result.metadata["market_price_verified"])
        self.assertEqual(result.metadata["verification_scope"], "APPROVED_BASE_POLICY_ONLY")
        self.assertTrue(result.verified)
        self.assertEqual(result.metadata["policy_status"], "APPROVED")

    def test_rejects_assets_other_than_twofunc(self):
        with self.assertRaisesRegex(ValueError, "only 2FUNC"):
            self.provider.get_value(self.make_request(asset="BTC"))

    def test_rejects_quote_assets_other_than_usd(self):
        with self.assertRaisesRegex(ValueError, "only USD"):
            self.provider.get_value(self.make_request(quote_asset="USDT"))

    def test_rejects_empty_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timestamp"):
            self.provider.get_value(self.make_request(timestamp=" "))


    def test_preserves_official_policy_identity_and_version(self):
        result = self.provider.get_value(self.make_request())

        self.assertEqual(
            result.metadata["policy_id"],
            "2FUNC_BASE_PRICE_PRE_LISTING",
        )
        self.assertEqual(result.metadata["policy_version"], "1.0.0")

    def test_preserves_policy_confidentiality_flags(self):
        result = self.provider.get_value(self.make_request())

        self.assertIs(result.metadata["confidential"], True)
        self.assertIs(result.metadata["public_disclosure"], False)

    def test_pending_policy_is_not_reported_as_verified(self):
        pending_policy = dict(self.provider._load_policy())
        pending_policy["status"] = "PENDING_APPROVAL"

        with patch.object(
            TwofuncBasePriceProvider,
            "_load_policy",
            return_value=pending_policy,
        ):
            result = self.provider.get_value(self.make_request())

        self.assertEqual(
            result.metadata["policy_status"],
            "PENDING_APPROVAL",
        )
        self.assertFalse(result.verified)


if __name__ == "__main__":
    unittest.main()
