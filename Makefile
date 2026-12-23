SHELL := /bin/bash

PODMAN ?= podman
TEST_PYTHON ?= python3
ifeq ($(origin TEST_IMAGE), undefined)
TEST_IMAGE := $(DEV_REGISTRY)/drycc/provider-helm-test:$(CODENAME)
TEST_IMAGE_TARGET := podman-build-test
endif

SOURCES_ROOT ?= $(abspath $(CURDIR)/..)
REPOSITORY_NAME ?= $(notdir $(CURDIR))

RUN_TEST = $(PODMAN) run --rm -i --network=none \
	-e PYTHONDONTWRITEBYTECODE=1 \
	-e ADDON_API_ROOT=/sources/api \
	-v $(SOURCES_ROOT):/sources:Z -w /sources/$(REPOSITORY_NAME) \
	--entrypoint sh $(TEST_IMAGE) \
	-lc '. init-stack; $(TEST_PYTHON) "$$@"' sh

RUN_API_TEST = $(PODMAN) run --rm -i --network=none \
	-e PYTHONDONTWRITEBYTECODE=1 \
	-v $(SOURCES_ROOT):/sources:Z -w /sources/api \
	--entrypoint sh $(TEST_IMAGE) \
	-lc '. init-stack; $(TEST_PYTHON) "$$@"' sh

.PHONY: check-dev-env podman-build-test test-style test-unit test-chart test-conformance test test-e2e build clean

check-dev-env:
	@test -n "$(DEV_REGISTRY)" || { echo "DEV_REGISTRY must be set; no default is allowed" >&2; exit 2; }
	@test -n "$(CODENAME)" || { echo "CODENAME must be set; no default is allowed" >&2; exit 2; }

podman-build-test: check-dev-env
	$(PODMAN) build \
		--build-arg DEV_REGISTRY=$(DEV_REGISTRY) \
		--build-arg CODENAME=$(CODENAME) \
		-t $(TEST_IMAGE) -f Dockerfile.test .

test-style: $(TEST_IMAGE_TARGET)
	$(RUN_TEST) -m flake8 tests
	bash -n _tests/provider-helm-e2e.sh _scripts/build.sh _scripts/publish.sh
	helm lint --strict charts/provider-helm
	git diff --check

test-unit: $(TEST_IMAGE_TARGET)
	$(RUN_TEST) -m unittest discover -s tests -v

test-chart: $(TEST_IMAGE_TARGET)
	helm lint --strict charts/provider-helm
	$(RUN_API_TEST) -m conformance sources \
		--provider provider-helm=/sources/$(REPOSITORY_NAME)/charts/provider-helm/files
	helm template drycc-addons-helm charts/provider-helm --namespace crossplane-system \
		| $(RUN_API_TEST) -m conformance manifests --manifest -

test-conformance: test-chart

test: test-style test-unit test-chart

test-e2e:
	bash _tests/provider-helm-e2e.sh

build:
	@bash _scripts/build.sh

clean:
	rm -rf _dist
