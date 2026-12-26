"""Экспортёр reports: journal_docx (§7).

Лента «Журнал» собирается в reports (только чтение field_data.record_history и
platform.audit.query()), не в platform. Реализация — следующим заходом.
"""

from __future__ import annotations

# TODO (next pass): экспорт журнала в DOCX.
