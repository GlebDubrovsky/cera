"""Сценарий построения структуры сайта по хлебным крошкам скриншотов."""

from scenarios.canvas_structure.canvas_structure import (
    CanvasStructureResult,
    CanvasStructureStopped,
    PageBreadcrumbs,
    run_canvas_structure,
)

__all__ = [
    'CanvasStructureResult',
    'CanvasStructureStopped',
    'PageBreadcrumbs',
    'run_canvas_structure',
]
