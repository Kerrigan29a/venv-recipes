UV ?= uv
ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif

# Keep uv sync and clean-all away from the user's tool environment.
export UV_PROJECT_ENVIRONMENT := .venv-dev
RUN := $(UV) run --no-sync
MANAGERS := $(patsubst recipes/%/recipe.py,manager-%,$(wildcard recipes/*/recipe.py))

.PHONY: check setup format lint test review build managers $(MANAGERS) clean clean-all cleanall

check: lint test

setup:
	$(UV) sync --locked --extra zstd

format: setup
	$(RUN) ruff format venv_recipes recipes scripts tests

lint: setup
	$(RUN) ruff check venv_recipes recipes scripts tests
	$(RUN) ruff format --check venv_recipes recipes scripts tests
	$(RUN) ty check --error-on-warning
	$(RUN) mypy

test: setup
	$(RUN) python -W error -m unittest discover -s tests -v

review: setup
	$(RUN) python -m scripts.review

build:
	$(UV) build --out-dir dist/engine

managers: $(MANAGERS)

$(MANAGERS): manager-%: recipes/%/recipe.py | setup
	$(RUN) python -m venv_recipes build "$<" --out-dir dist/managers

clean:
	$(PYTHON) -IB scripts/clean.py

clean-all:
	$(PYTHON) -IB scripts/clean.py --all

cleanall: clean-all
