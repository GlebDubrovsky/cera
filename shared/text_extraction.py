"""Извлечение текстового фрагмента между маркерами для валидаторов ответов ИИ."""

from __future__ import annotations


class TextExtractionError(ValueError):
    """Ответ не содержит ожидаемых маркеров начала или конца."""


def extract_between_markers(text: str, start_marker: str, end_marker: str) -> str:
    """Возвращает фрагмент от первого ``start_marker`` до последнего ``end_marker``.

    Общий контракт валидаторов ответа нейросети: ответ должен содержать требуемую
    конструкцию, а лишние символы до ``start_marker`` и после ``end_marker``
    (пояснения, markdown-обёртки, кавычки) должны быть отброшены. Фрагмент
    включает оба маркера и обрезается по краям.
    """
    if not isinstance(text, str):
        raise TextExtractionError('Ответ модели должен быть строкой.')
    if not isinstance(start_marker, str) or not start_marker:
        raise TextExtractionError('Маркер начала не должен быть пустым.')
    if not isinstance(end_marker, str) or not end_marker:
        raise TextExtractionError('Маркер конца не должен быть пустым.')

    start = text.find(start_marker)
    if start < 0:
        raise TextExtractionError(f'Ответ не содержит маркер начала {start_marker!r}.')
    end = text.rfind(end_marker)
    if end < start:
        raise TextExtractionError(f'Ответ не содержит маркер конца {end_marker!r} после начала.')
    return text[start:end + len(end_marker)].strip()


__all__ = ['TextExtractionError', 'extract_between_markers']
