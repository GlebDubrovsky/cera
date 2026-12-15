"""Универсальный сценарий «Проверка ссылок»."""

from .link_checker import (
    LinkCheckerResult,
    LinkCheckerStopped,
    run_link_checker,
)

__all__ = [
    'LinkCheckerResult',
    'LinkCheckerStopped',
    'run_link_checker',
]
