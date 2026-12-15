"""Менеджер ссылок: проверка, классификация и хранение URL категорий и товаров сайта."""

from .link_manager import (
    ACTION_ADD,
    ACTION_REMOVE,
    LinkManagerResult,
    LinkManagerStopped,
    run_link_manager,
)

__all__ = [
    'ACTION_ADD',
    'ACTION_REMOVE',
    'LinkManagerResult',
    'LinkManagerStopped',
    'run_link_manager',
]
