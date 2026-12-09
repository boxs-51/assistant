"""PS-F01 RED-first: personal server bootstrap, route configuration, auth boundaries."""
import importlib
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from se.src.infrastructure.config.schemas import ConfigSchema

ROOT = Path(__file__).resolve().parents[3]


def base_config(*, routing=None, secrets=True):
    raw = {
        "gateway": {"host": "0.0.0.0", "allowed_origins": ["*"]},
        "auth": {"enable": False, "allow_guest": True,
            "jwt_secret_key": "J" * 48 if secrets else "",
            "session_secret_key": "S" * 48 if secrets else ""},
        "provider": {"priority": ["mock"], "routing_rules_path":
                     str(routing or ROOT / "config" / "routing_rules.yaml"),
                     "configs": {"mock": {"enabled": True, "base_url": "http://mock.invalid"}}},
    }
    return ConfigSchema.model_validate(raw)


def personal():
    return importlib.import_module("se.src.personal_server")


def test_f01_default_provider_rules_file_is_a_valid_fallback_contract():
    configured = yaml.safe_load((ROOT / "se/config/default.yaml").read_text(encoding="utf8"))
    relative = configured["provider"]["routing_rules_path"]
    actual = ROOT / relative
    assert actual.is_file(), "The configured provider routing YAML must actually exist"
    parsed = yaml.safe_load(actual.read_text(encoding="utf8"))
    assert isinstance(parsed, dict) and isinstance(parsed.get("rules"), list)


def test_f02_personal_profile_requires_authenticated_loopback_only():
    cfg = personal().prepare_personal_config(base_config(), repo_root=ROOT)
    assert cfg.gateway.host == "127.0.0.1"
    assert cfg.auth.enable is True and cfg.auth.allow_guest is False
    assert "*" not in cfg.gateway.allowed_origins
    assert cfg.agent.selection_policy.mode == "LEGACY"
    assert cfg.agent.durable_turn_writer_enabled is False
    assert cfg.agent.post_audit_lifecycle_enabled is False
    assert Path(cfg.provider.routing_rules_path).is_file()


def test_f03_personal_profile_never_accepts_unset_auth_secrets():
    with pytest.raises((ValueError, RuntimeError), match="AUTH|secret"):
        personal().prepare_personal_config(base_config(secrets=False), repo_root=ROOT)


def test_f04_personal_profile_fails_closed_on_missing_or_corrupt_rules(tmp_path):
    missing = tmp_path / "missing.yaml"
    with pytest.raises((ValueError, RuntimeError), match="routing|rules"):
        personal().prepare_personal_config(base_config(routing=missing), repo_root=ROOT)
    corrupt = tmp_path / "corrupt.yaml"
    corrupt.write_text("rules: 'should-be-a-list'\n", encoding="utf8")
    with pytest.raises((ValueError, RuntimeError), match="routing|rules"):
        personal().prepare_personal_config(base_config(routing=corrupt), repo_root=ROOT)


def test_f05_personal_profile_rejects_enforced_and_durable_activation():
    cfg = base_config()
    agent = cfg.agent.model_copy(update={"selection_policy":
        cfg.agent.selection_policy.model_copy(update={"mode": "ENFORCED"})})
    with pytest.raises((ValueError, RuntimeError), match="LEGACY|ENFORCED"):
        personal().prepare_personal_config(cfg.model_copy(update={"agent": agent}), repo_root=ROOT)


def test_f06_personal_profile_validates_external_provider_availability():
    cfg = base_config()
    provider = cfg.provider.model_copy(update={
        "priority": ["not-a-provider"],
        "configs": {"mock": cfg.provider.configs["mock"]},
    })
    with pytest.raises((ValueError, RuntimeError), match="provider|Provider"):
        personal().prepare_personal_config(cfg.model_copy(update={"provider": provider}), repo_root=ROOT)


def test_f07_invalid_route_entry_does_not_silently_fallback(tmp_path):
    f = tmp_path / "bad.yaml"
    f.write_text("rules:\n  - models: ['*']\n    provider_chain: ['unknown']\n", encoding="utf8")
    with pytest.raises((ValueError, RuntimeError), match="provider|routing|rule"):
        personal().prepare_personal_config(base_config(routing=f), repo_root=ROOT)


def test_f08_factory_keeps_boot_config_without_changing_server_main(monkeypatch):
    from se.src import main as main_module
    cfg = personal().prepare_personal_config(base_config(), repo_root=ROOT)
    seen = []
    from types import SimpleNamespace
    app = SimpleNamespace(state=SimpleNamespace())
    def create_app(configured, *, personal_profile=False):
        seen.append((configured, personal_profile))
        return app

    monkeypatch.setattr(main_module, "create_app", create_app)
    assert personal().create_personal_app(cfg) is app
    assert seen == [(cfg, True)]


def test_f16_personal_storage_paths_are_independent_of_launch_cwd(tmp_path):
    cfg = base_config()
    raw = cfg.model_dump(mode="python")
    raw["storage"] = {"drivers": {
        "sqlite": {"enabled": True, "required": True,
                   "options": {"path": "data/personal.sqlite"}},
        "object-local": {"enabled": True, "required": True,
                         "options": {"root": "data/personal-assets"}},
        "chroma": {"enabled": False, "required": False,
                   "options": {"path": "data/personal-chroma"}},
    }}
    prepared = personal().prepare_personal_config(
        ConfigSchema.model_validate(raw), repo_root=ROOT
    )
    for driver, key, relative in (
        ("sqlite", "path", "data/personal.sqlite"),
        ("object-local", "root", "data/personal-assets"),
        ("chroma", "path", "data/personal-chroma"),
    ):
        path = Path(prepared.storage.drivers[driver].options[key])
        assert path == (ROOT / relative).resolve()
        assert path.is_absolute(), "Run from a different cwd cannot relocate data"


def test_f17_personal_storage_absolute_paths_remain_owner_owned(tmp_path):
    cfg = base_config()
    raw = cfg.model_dump(mode="python")
    absolute = tmp_path / "custom-owner.sqlite"
    raw["storage"] = {"drivers": {
        "sqlite": {"enabled": True, "required": True,
                   "options": {"path": str(absolute)}}
    }}
    prepared = personal().prepare_personal_config(
        ConfigSchema.model_validate(raw), repo_root=ROOT
    )
    assert prepared.storage.drivers["sqlite"].options["path"] == str(absolute.resolve())


def test_f18_personal_main_never_binds_public_or_reloads(monkeypatch):
    import uvicorn
    mod = personal()
    config = mod.prepare_personal_config(base_config(), repo_root=ROOT)
    app = object()
    seen = []
    monkeypatch.setattr(mod, "load_personal_config", lambda: config)
    monkeypatch.setattr(mod, "create_personal_app", lambda cfg: app)
    monkeypatch.setattr(uvicorn, "run", lambda got, **opts: seen.append((got, opts)))
    mod.main()
    assert len(seen) == 1
    assert seen[0][0] is app
    assert seen[0][1]["host"] == "127.0.0.1"
    assert seen[0][1]["reload"] is False
    assert seen[0][1]["workers"] == 1


def test_f20_profile_loader_uses_repo_yaml_and_environment_secrets(monkeypatch):
    mod = personal()
    monkeypatch.setenv("GATEWAY_AUTH__JWT_SECRET_KEY", "environment-jwt-" + "J" * 42)
    monkeypatch.setenv("GATEWAY_AUTH__SESSION_SECRET_KEY", "environment-session-" + "S" * 42)
    cfg = mod.load_personal_config(repo_root=ROOT)
    assert cfg.auth.enable is True and cfg.auth.allow_guest is False
    assert cfg.gateway.host == "127.0.0.1"
    assert Path(cfg.provider.routing_rules_path).is_file()
    assert cfg.agent.selection_policy.mode == "LEGACY"
    if "sqlite" in cfg.storage.drivers:
        assert Path(cfg.storage.drivers["sqlite"].options["path"]).is_absolute()


def test_f21_personal_factory_fences_unsafe_caller_supplied_config(monkeypatch):
    from se.src import main as main_module
    mod = personal()
    seen = []
    from types import SimpleNamespace
    app = SimpleNamespace(state=SimpleNamespace())
    def create_app(configured, *, personal_profile):
        assert personal_profile is True
        seen.append(configured)
        return app

    monkeypatch.setattr(main_module, "create_app", create_app)
    assert mod.create_personal_app(base_config()) is app
    assert len(seen) == 1
    assert seen[0].gateway.host == "127.0.0.1"
    assert seen[0].auth.enable is True and seen[0].auth.allow_guest is False
    assert seen[0].agent.selection_policy.mode == "LEGACY"


@pytest.mark.asyncio
async def test_personal_lifespan_has_one_owner_per_database(tmp_path, monkeypatch):
    from se.src import main as main_module

    started = []

    @asynccontextmanager
    async def lifespan(app):
        started.append(app)
        yield

    monkeypatch.setattr(main_module, "create_app", lambda _, **kwargs: FastAPI(lifespan=lifespan))

    def create(path):
        raw = base_config().model_dump(mode="python")
        raw["storage"] = {"drivers": {"sqlite": {
            "enabled": True, "required": True, "options": {"path": str(path)},
        }}}
        return personal().create_personal_app(ConfigSchema.model_validate(raw))

    first = create(tmp_path / "personal.sqlite")
    same_store = create(tmp_path / "personal.sqlite")
    other_store = create(tmp_path / "restore.sqlite")
    async with first.router.lifespan_context(first):
        with pytest.raises(RuntimeError, match="Personal SQLite database is already in use"):
            async with same_store.router.lifespan_context(same_store):
                pytest.fail("Second Personal Server started on the same database")
        assert started == [first]
        async with other_store.router.lifespan_context(other_store):
            assert started == [first, other_store]

    async with same_store.router.lifespan_context(same_store):
        assert started == [first, other_store, same_store]
