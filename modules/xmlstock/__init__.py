"""Публичный интерфейс клиента XMLStock."""

from modules.xmlstock.service import (
    XMLStockAPIError,
    XMLStockConfigurationError,
    XMLStockInputError,
    request_xmlstock,
    request_xmlstock_batch,
)

__all__ = [
    'XMLStockAPIError',
    'XMLStockConfigurationError',
    'XMLStockInputError',
    'request_xmlstock',
    'request_xmlstock_batch',
]
