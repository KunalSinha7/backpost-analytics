"""Import rules for backend/app (docs/data-architecture.md, #128).

`app` is split into modules that talk through the database (tables and the job
queue), not by calling each other:

- `core`: settings, DB session, table models, the job queue. Imports none of
  the other modules.
- `ingestion`, `transform`, `stats`, `api`: each imports only `core`.

Inside a module, routes -> services -> repositories.

Composition roots wire modules together and sit outside every module, so these
rules don't cover them: `app.main` (the API), `app.worker` (the worker, which
imports `ingestion` to register its tasks), `app.initial_data`,
`app.backend_pre_start`, `app.tests_pre_start` and `app.alembic`.
"""

from itertools import permutations
from pathlib import Path

import pytest
from pytestarch import EvaluableArchitecture, Rule, get_evaluable_architecture

_APP_PATH = str(Path(__file__).parent.parent / "app")

MODULES = ["app.ingestion", "app.transform", "app.stats", "app.api"]


@pytest.fixture(scope="session")
def arch() -> EvaluableArchitecture:
    return get_evaluable_architecture(_APP_PATH, _APP_PATH)


@pytest.fixture(scope="session")
def arch_with_libraries() -> EvaluableArchitecture:
    return get_evaluable_architecture(
        _APP_PATH, _APP_PATH, exclude_external_libraries=False
    )


# ── Module boundaries ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("importer", "imported"), list(permutations(MODULES, 2)))
def test_modules_do_not_import_each_other(
    arch: EvaluableArchitecture, importer: str, imported: str
) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of(importer)
        .should_not()
        .import_modules_that()
        .are_sub_modules_of(imported)
    ).assert_applies(arch)


@pytest.mark.parametrize("imported", MODULES)
def test_core_imports_no_other_module(
    arch: EvaluableArchitecture, imported: str
) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of("app.core")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of(imported)
    ).assert_applies(arch)


@pytest.mark.parametrize("imported", ["app.ingestion", "app.transform", "app.stats"])
def test_api_process_does_not_import_pipeline_modules(
    arch: EvaluableArchitecture, imported: str
) -> None:
    # The API defers jobs by task name, so its entry point never loads the
    # code those jobs run.
    (
        Rule()
        .modules_that()
        .are_named("app.main")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of(imported)
    ).assert_applies(arch)


def test_only_ingestion_calls_statsbomb(
    arch_with_libraries: EvaluableArchitecture,
) -> None:
    ingestion = [
        m for m in arch_with_libraries.modules if m.startswith("app.ingestion.")
    ]
    # Documented, temporary exception: GET /soccer/competitions/available
    # (app.api.routes.competition) still calls StatsBomb from the API. P2
    # (#129) switches it to read the synced catalog, then drop the exception.
    allowed = [*ingestion, "app.api.routes.competition"]
    (
        Rule()
        .modules_that()
        .are_named("statsbombpy")
        .should_not()
        .be_imported_by_modules_except_modules_that()
        .are_named(allowed)
    ).assert_applies(arch_with_libraries)


# ── Layers inside a module ─────────────────────────────────────────────────


def test_routes_do_not_import_repositories(arch: EvaluableArchitecture) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of("app.api.routes")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of("app.api.repositories")
    ).assert_applies(arch)


@pytest.mark.parametrize("module", ["app.api", "app.ingestion", "app.core"])
def test_services_do_not_import_routes(
    arch: EvaluableArchitecture, module: str
) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of(f"{module}.services")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of("app.api.routes")
    ).assert_applies(arch)


@pytest.mark.parametrize("module", ["app.api", "app.ingestion"])
def test_repositories_do_not_import_services(
    arch: EvaluableArchitecture, module: str
) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of(f"{module}.repositories")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of(f"{module}.services")
    ).assert_applies(arch)


def test_api_repositories_do_not_import_routes(arch: EvaluableArchitecture) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of("app.api.repositories")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of("app.api.routes")
    ).assert_applies(arch)


def test_models_do_not_import_services(arch: EvaluableArchitecture) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of("app.core.models")
        .should_not()
        .import_modules_that()
        .are_sub_modules_of("app.core.services")
    ).assert_applies(arch)


def test_models_do_not_import_the_queue(arch: EvaluableArchitecture) -> None:
    (
        Rule()
        .modules_that()
        .are_sub_modules_of("app.core.models")
        .should_not()
        .import_modules_that()
        .are_named("app.core.queue")
    ).assert_applies(arch)
