.PHONY: install dev test lint clean analyze help

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

install: ## Install the package
	pip install -e .

dev: ## Install with dev dependencies
	pip install -e ".[dev,llm]"

test: ## Run tests
	python -m pytest tests/ -v --tb=short

lint: ## Run basic linting
	python -m py_compile cli.py
	python -m py_compile query_engine/engine.py
	@echo "All files compile OK"

clean: ## Remove build artifacts
	rm -rf build/ dist/ *.egg-info .archaeology/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

analyze: ## Analyze this project itself (dogfooding)
	python -m cli analyze . --output-dir ./.archaeology

package: ## Create distribution package
	pip install build
	python -m build
