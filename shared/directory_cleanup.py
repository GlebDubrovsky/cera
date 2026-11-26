"""Очистка содержимого каталога."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def clear_directory(path: str | Path) -> None:
    """Удаляет файлы, ссылки и вложенные каталоги внутри ``path``."""
    for filename in os.listdir(path):
        file_path = os.path.join(path, filename)
        try:
            if os.path.isfile(file_path) or os.path.islink(file_path):
                os.unlink(file_path)
            elif os.path.isdir(file_path):
                shutil.rmtree(file_path)
        except OSError as error:
            print(
                f'[DIR_CLEANUP][DELETE][FAILURE] {type(error).__name__} для {filename}.',
                flush=True,
            )
