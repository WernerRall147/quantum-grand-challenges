"""Unit tests for the cost model: AI/ML pricing + hardware-grounded quantum cost.

Covers the additions that introduced Azure Machine Learning instance-size
pricing and the feasibility-aware capping that prevents fault-tolerant resource
estimates from producing physically meaningless headline costs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agents.classifier import azure_pricing  # noqa: E402
from agents.classifier.cost_model import (  # noqa: E402
    REPRESENTATIVE_NISQ_DEPTH,
    estimate_aml_cost,
    estimate_quantum_cost,
    quantum_hardware_feasibility,
)


class TestAmlPricing:
    def test_provider_and_sku(self):
        aml = estimate_aml_cost(compute_hours=1.0, instance_size="medium")
        assert aml["provider"] == "Azure Machine Learning"
        assert aml["sku"] == azure_pricing.AML_INSTANCE_SIZES["medium"]
        assert aml["instance_size"] == "medium"

    def test_cost_orders_by_instance_size(self):
        small = estimate_aml_cost(compute_hours=2.0, instance_size="small")
        medium = estimate_aml_cost(compute_hours=2.0, instance_size="large")
        # CPU small must be cheaper than A100 large for the same wall time.
        assert small["estimated_cost_usd"] < medium["estimated_cost_usd"]

    def test_cost_scales_with_hours(self):
        one = estimate_aml_cost(compute_hours=1.0, instance_size="medium")
        ten = estimate_aml_cost(compute_hours=10.0, instance_size="medium")
        assert ten["estimated_cost_usd"] > one["estimated_cost_usd"]

    def test_unknown_size_falls_back_to_default(self):
        aml = estimate_aml_cost(compute_hours=1.0, instance_size="enormous")
        assert aml["sku"] == azure_pricing.AML_INSTANCE_SIZES[azure_pricing.DEFAULT_AML_INSTANCE]


class TestHardwareFeasibility:
    def test_ft_projection_flagged_not_feasible(self):
        feas = quantum_hardware_feasibility(132_000, "azure_quantum_quantinuum_h2", logical_depth=10_000)
        assert feas["feasible_today"] is False
        # Width capped to device, depth capped to the representative NISQ bound.
        assert feas["priced_circuit_qubits"] == feas["hardware_qubits"]
        assert feas["priced_circuit_depth"] == REPRESENTATIVE_NISQ_DEPTH

    def test_small_circuit_is_feasible(self):
        feas = quantum_hardware_feasibility(20, "azure_quantum_ionq_aria", logical_depth=50)
        assert feas["feasible_today"] is True
        assert feas["priced_circuit_qubits"] == 20
        assert feas["priced_circuit_depth"] == 50


class TestDeScareGuarantee:
    def test_fault_tolerant_estimate_stays_bounded(self):
        """A 1M-qubit FT estimate must not produce an absurd headline cost."""
        feas = quantum_hardware_feasibility(1_000_000, "azure_quantum_quantinuum_h2", logical_depth=1_000_000)
        q = estimate_quantum_cost(
            physical_qubits=feas["priced_circuit_qubits"],
            runtime_ns=10_000_000_000,
            target_platform="azure_quantum_quantinuum_h2",
            shots=256,
            logical_depth=feas["priced_circuit_depth"],
        )
        cost = q["estimated_cost_usd"]
        assert isinstance(cost, (int, float))
        # Bounded: grounded to a 56-qubit, depth-capped circuit at official rates.
        # The pre-fix code produced > $1e12 here.
        assert cost < 1_000_000


class TestRetailPricesRequest:
    """The live-rate request must be a URL http.client accepts.

    The space was listed as safe when encoding the $filter, so every request carried raw
    spaces and raised "URL can't contain control characters", and every rate on the cost
    panel came from the static fallback while being described as live.
    """

    def test_the_filter_is_sent_fully_encoded(self, monkeypatch):
        import http.client
        import urllib.parse

        sent = []

        class _Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"Items": [{"retailPrice": 3.6}]}'

        def fake_urlopen(request, timeout=None):
            sent.append(request.full_url)
            parts = urllib.parse.urlsplit(request.full_url)
            http.client.HTTPConnection("prices.azure.com")._validate_path(f"{parts.path}?{parts.query}")
            return _Response()

        monkeypatch.setattr(azure_pricing.urllib.request, "urlopen", fake_urlopen)
        flt = "armSkuName eq 'Standard_HB120rs_v3' and armRegionName eq 'eastus'"
        items = azure_pricing._fetch_retail_prices(flt)

        assert items == [{"retailPrice": 3.6}]
        assert " " not in sent[0]
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(sent[0]).query)
        assert query["$filter"] == [flt]


class TestComputeRateCache:
    @pytest.fixture
    def pricing(self, monkeypatch, tmp_path):
        clock = Mock()
        clock.time.return_value = 1_700_000_000
        retail = Mock(return_value=[{"unitOfMeasure": "1 Hour", "retailPrice": 10.0}])
        monkeypatch.setattr(azure_pricing, "time", clock)
        monkeypatch.setattr(azure_pricing, "_fetch_retail_prices", retail)
        monkeypatch.setattr(azure_pricing, "CACHE_DIR", tmp_path)
        monkeypatch.setattr(azure_pricing, "CACHE_FILE", tmp_path / "azure_pricing.json")
        return clock, retail

    @pytest.mark.parametrize("other_sku, region", [
        (azure_pricing.DEFAULT_GPU_SKU, azure_pricing.DEFAULT_REGION),
        (azure_pricing.DEFAULT_HPC_SKU, "westus"),
    ])
    def test_unrelated_lookup_does_not_extend_price_lifetime(self, pricing, other_sku, region):
        clock, retail = pricing
        assert azure_pricing.estimate_hpc_compute_cost(2)["estimated_cost_usd"] == 20.0

        clock.time.return_value += 23 * 3600
        other = azure_pricing.fetch_azure_compute_rates([other_sku], region=region)
        clock.time.return_value += 2 * 3600
        retail.return_value = [{"unitOfMeasure": "1 Hour", "retailPrice": 20.0}]

        assert azure_pricing.estimate_hpc_compute_cost(2)["estimated_cost_usd"] == 40.0
        assert azure_pricing.fetch_azure_compute_rates([other_sku], region=region) == other
        assert retail.call_count == 3

    def test_partial_hit_keeps_the_retail_price_during_an_outage(self, pricing):
        _, retail = pricing
        hit, miss = azure_pricing.DEFAULT_GPU_SKU, azure_pricing.DEFAULT_HPC_SKU
        original = azure_pricing.fetch_azure_compute_rates([hit])
        retail.reset_mock()
        retail.return_value = []

        rates = azure_pricing.fetch_azure_compute_rates([miss, hit, miss])

        assert list(rates) == [miss, hit]
        assert rates[hit] == original[hit]
        assert rates[miss]["source"] == "static_fallback"
        retail.assert_called_once()
        assert miss in retail.call_args.args[0]

    def test_a_damaged_entry_does_not_invalidate_other_prices(self, pricing):
        _, retail = pricing
        good, damaged = azure_pricing.DEFAULT_GPU_SKU, azure_pricing.DEFAULT_HPC_SKU
        original = azure_pricing.fetch_azure_compute_rates([good, damaged])
        cache = json.loads(azure_pricing.CACHE_FILE.read_text(encoding="utf-8"))
        cache["compute_rates"][azure_pricing.DEFAULT_REGION][damaged] = None
        azure_pricing.CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")
        retail.return_value = [{"unitOfMeasure": "1 Hour", "retailPrice": 30.0}]

        rates = azure_pricing.fetch_azure_compute_rates([good, damaged])

        assert rates[good] == original[good]
        assert rates[damaged]["usd_per_hour"] == 30.0

    def test_legacy_timestamp_is_not_trusted_and_forced_refresh_is_cached(self, pricing):
        clock, retail = pricing
        sku = azure_pricing.DEFAULT_HPC_SKU
        legacy = {
            "fetched_at": clock.time(),
            "compute_rates": {azure_pricing.DEFAULT_REGION: {sku: {"usd_per_hour": 1.0}}},
        }
        azure_pricing.CACHE_FILE.write_text(json.dumps(legacy), encoding="utf-8")
        assert azure_pricing.fetch_azure_compute_rates([sku])[sku]["usd_per_hour"] == 10.0

        retail.return_value = [{"unitOfMeasure": "1 Hour", "retailPrice": 15.0}]
        refreshed = azure_pricing.fetch_azure_compute_rates([sku], use_cache=False)
        assert refreshed[sku]["usd_per_hour"] == 15.0
        assert azure_pricing.fetch_azure_compute_rates([sku]) == refreshed
        assert retail.call_count == 2
