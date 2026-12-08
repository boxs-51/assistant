import json
import logging
import os
from typing import Dict, Any

logger = logging.getLogger(__name__)


class ConfigLoader:
    """Chuyên trách tải file cấu hình (setting.json) và Hiến pháp (AGENT.md)"""
    def __init__(self, config_dir: str):
        self.config_dir = config_dir

    def load_settings(self) -> Dict[str, Any]:
        possible_paths = [
            os.path.join(self.config_dir, "setting.json"),
            os.path.join(self.config_dir, "settings.json")
        ]
        for path in possible_paths:
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        settings = json.load(f)
                except (OSError, ValueError) as error:
                    logger.warning("Không đọc được cấu hình %s (%s)", path, type(error).__name__)
                    return {}
                logger.info("Đã nạp cấu hình từ %s", path)
                return settings
        logger.warning("Không tìm thấy file cấu hình trong %s", self.config_dir)
        return {}

    def load_constitution(self) -> str:
        path = os.path.join(self.config_dir, "AGENT.md")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                constitution = f.read()
            logger.info("Đã nạp AGENT.md từ %s", path)
            return constitution
        logger.info("Không tìm thấy AGENT.md trong %s", self.config_dir)
        return ""
