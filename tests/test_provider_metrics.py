import unittest

from app.metrics.provider import build_provider_metric_cards


class ProviderMetricAdapterTests(unittest.TestCase):
    def setUp(self):
        self.company = {"name": "Example Limited", "symbol": "EXAMPLE", "isin": "INE000A01000"}
        self.bundle = {
            "provider": "Mock fundamentals",
            "statement_type": "consolidated",
            "time_period": "yearly",
            "income": {"data": {
                "units_in": "crore",
                "income_statement": [
                    {"category": "revenue", "history": [
                        {"period": "Mar 2025", "value": 100},
                        {"period": "Mar 2026", "value": 125},
                    ]},
                    {"category": "operating_profit", "history": [
                        {"period": "Mar 2025", "value": 10},
                        {"period": "Mar 2026", "value": 20},
                    ]},
                    {"category": "net_profit", "history": [
                        {"period": "Mar 2025", "value": 5},
                        {"period": "Mar 2026", "value": 10},
                    ]},
                ],
            }},
        }

    def test_provider_metrics_use_canonical_calculation_layer(self):
        cards = build_provider_metric_cards(self.company, self.bundle)
        op_margin = next(x for x in cards if x["label"] == "Operating margin")
        net_margin = next(x for x in cards if x["label"] == "Net profit margin")
        growth = next(x for x in cards if x["label"] == "Revenue growth (year over year)")
        self.assertEqual(op_margin["value"], "16.00%")
        self.assertEqual(net_margin["value"], "8.00%")
        self.assertEqual(growth["value"], "25.00%")
        self.assertEqual(op_margin["calculation_status"], "calculated")
        self.assertIn("operating_profit", op_margin["input_values"])

    def test_no_comparable_prior_year_means_no_growth_card(self):
        self.bundle["income"]["data"]["income_statement"][0]["history"] = [
            {"period": "Mar 2026", "value": 125}
        ]
        cards = build_provider_metric_cards(self.company, self.bundle)
        self.assertFalse(any(x["label"] == "Revenue growth (year over year)" for x in cards))


if __name__ == "__main__":
    unittest.main()
