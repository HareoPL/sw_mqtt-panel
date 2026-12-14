.PHONY: test-pr-safe test-contract test-sim test-live-bench

test-pr-safe: test-contract test-sim

test-contract:
	python3 -m pytest tests/contract -q || python -m pytest tests/contract -q

test-sim:
	python3 -m pytest sim_device/tests -q || python -m pytest sim_device/tests -q

test-live-bench:
	@echo "Brak skonfigurowanego stanowiska live-bench (zobacz tests/README.md)"
