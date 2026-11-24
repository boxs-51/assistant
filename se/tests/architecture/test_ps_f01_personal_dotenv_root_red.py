"""P0-01 RED-first personal loader uses canonical repo-root .env, not CWD.

Mock ConfigLoader.load_config so no actual secret file or environment is read.
"""
from pathlib import Path
from se.src.infrastructure.config.core import ConfigLoader
from se.src.personal_server import load_personal_config
from se.tests.architecture.test_ps_f01_personal_bootstrap import base_config


def test_personal_profile_pins_dotenv_source_to_owner_repo_root(tmp_path,monkeypatch):
    root=tmp_path/"personal-repository"
    (root/"se"/"config").mkdir(parents=True)
    (root/"se"/"config"/"default.yaml").write_text("qa: synthetic",encoding="utf8")
    outside=tmp_path/"unrelated-working-directory"
    outside.mkdir()
    seen=[]
    def fake_load(self):
        yaml,dotenv,env=self._get_sources()
        seen.append((yaml.file_path,dotenv.dotenv_path))
        return base_config()
    monkeypatch.setattr(ConfigLoader,"load_config",fake_load)
    monkeypatch.chdir(outside)
    cfg=load_personal_config(repo_root=root)
    assert cfg.gateway.host=="127.0.0.1"
    assert seen==[(str((root/"se"/"config"/"default.yaml").resolve()),
                   str((root/".env").resolve()))]


def test_legacy_config_loader_still_defaults_to_relative_dotenv():
    yaml,dotenv,env=ConfigLoader()._get_sources()
    assert yaml.file_path=="config/default.yaml"
    assert dotenv.dotenv_path==".env"
