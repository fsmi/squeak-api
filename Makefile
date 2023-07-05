SETUPPY = ./setup.py
SETUPPYOPTS =

.PHONY: build sdist bdist
build sdist bdist:
	$(SETUPPY) $(SETUPPYOPTS) $@

.PHONY: docs
docs:
	$(MAKE) -C docs $(format)

.PHONY: test
test:
	$(MAKE) -C docs doctest
	pytest --cov-report term:skip-covered --cov=squeak_api

.PHONY: schema
schema:
	python3 generate_schema_definition.py schema

.PHONY: spell
spell:
	codespell . -S "./.*" -S "./squeak_api/.*" -S "*.pdf"

.PHONY: check
check:
	isort . && mypy . && flake8 . && make spell

.PHONY: clean
clean:
	# python cache files
	find -name '*.pyc' -delete
	find -name '__pycache__' -execdir rm -rf '{}' +

	# testing and coverage
	rm -rf .mypy_cache .pytest_cache htmlcov
	rm -f .coverage coverage.json coverage.xml
	find -name '*,cover' -delete

	# setuptools
	rm -rf dist build
	find -name '*.egg-info' -execdir rm -rf '{}' +

	# Docs
	$(MAKE) -C docs $@

	# Schema
	rm -rf schema
