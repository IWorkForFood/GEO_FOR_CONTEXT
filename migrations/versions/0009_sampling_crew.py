"""Восстановить экипажи уже принятых с телефона карточек из _prognoz.executor."""

from alembic import op

revision = "0009_sampling_crew"
down_revision = "0008_device_owner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Не трогаем правки десктопа. Старые ФИО не связываем с людьми по совпадению имени.
    op.execute(r"""
        WITH crews AS (
            SELECT sr.id, array_agg(DISTINCT btrim(part)::uuid) AS ids
            FROM field_data.sampling_record sr
            CROSS JOIN LATERAL regexp_split_to_table(
                sr.values #>> '{_prognoz,executor}', E'[,;\n]'
            ) AS part
            WHERE sr.last_source = 'phone' AND cardinality(sr.executors) = 0
              AND btrim(part) ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
            GROUP BY sr.id
        )
        UPDATE field_data.sampling_record sr
        SET executors = crews.ids, record_version = sr.record_version + 1
        FROM crews WHERE sr.id = crews.id
    """)


def downgrade() -> None:
    # Восстановленные исполнители — полевые данные, их не удаляем при откате кода.
    pass
