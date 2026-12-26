"""Unit-тесты чистой проверки карточки по форме (app/field_data/card_validation.py).

БД не нужна: функции чистые. Форма строится Pydantic-моделями `project/forms.py`.
Проверяем: обязательность, типы (number/text/list), варианты списка (inline и справочник),
allow_custom и критерий sampled_rule.
"""

from __future__ import annotations

from uuid import uuid4

from app.field_data import card_validation as cv
from app.project.forms import FormDefinition, FormField, SampledRule


def _form(fields, required=None) -> FormDefinition:
    return FormDefinition(
        scope="sampling_point",
        version_no=1,
        fields=fields,
        sampled_rule=SampledRule(required=required or []),
    )


def test_phone_field_dict_parses_and_validates() -> None:
    """Поле в том виде, как его кладёт телефон в form_definition.fields (name + type list/
    number + order), читается FormDefinition и работает в card_validation. Телефон перешёл
    со старых label/select на этот формат — см. ProjectStructureWire.encodeField."""
    form = FormDefinition.model_validate({
        "scope": "sampling_point",
        "version_no": 1,
        "fields": [
            {"id": "depth", "name": "Глубина", "type": "number", "required": True, "order": 0},
            {"id": "litho", "name": "Литология", "type": "list",
             "options": ["Гранит", "Базальт"], "required": False, "order": 1},
        ],
        "sampled_rule": {"required": ["depth"]},
    })
    assert [f.name for f in form.fields] == ["Глубина", "Литология"]
    assert cv.validate({"depth": 1.5, "litho": "Гранит"}, form) == []
    assert [e.code for e in cv.validate({"litho": "Мрамор"}, form)] == ["required", "not_in_options"]


def test_valid_card_no_errors() -> None:
    form = _form([
        FormField(id="depth", name="Глубина", type="number", required=True),
        FormField(id="note", name="Примечание", type="text"),
    ])
    assert cv.validate({"depth": 1.5, "note": "ок"}, form) == []


def test_required_missing() -> None:
    form = _form([FormField(id="depth", name="Глубина", type="number", required=True)])
    errors = cv.validate({}, form)
    assert [e.code for e in errors] == ["required"]
    assert errors[0].field == "depth"


def test_blank_string_counts_as_missing() -> None:
    form = _form([FormField(id="note", name="Примечание", type="text", required=True)])
    assert [e.code for e in cv.validate({"note": "   "}, form)] == ["required"]


def test_number_type_rejects_string_and_bool() -> None:
    form = _form([FormField(id="depth", name="Глубина", type="number")])
    assert [e.code for e in cv.validate({"depth": "1.5"}, form)] == ["type"]
    assert [e.code for e in cv.validate({"depth": True}, form)] == ["type"]
    assert cv.validate({"depth": 2}, form) == []        # int — число


def test_list_inline_options() -> None:
    form = _form([FormField(id="color", name="Цвет", type="list",
                            options=["Коричневый", "Серый"])])
    assert cv.validate({"color": "Серый"}, form) == []
    assert [e.code for e in cv.validate({"color": "Синий"}, form)] == ["not_in_options"]


def test_list_allow_custom_accepts_any() -> None:
    form = _form([FormField(id="color", name="Цвет", type="list",
                            options=["Серый"], allow_custom=True)])
    assert cv.validate({"color": "Нестандартный"}, form) == []


def test_list_from_dictionary_options() -> None:
    dict_id = uuid4()
    form = _form([FormField(id="lith", name="Литология", type="list", dictionary_id=dict_id)])
    opts = {dict_id: ["Гранит", "Базальт"]}
    assert cv.validate({"lith": "Гранит"}, form, opts) == []
    assert [e.code for e in cv.validate({"lith": "Мрамор"}, form, opts)] == ["not_in_options"]


def test_sampled_rule() -> None:
    form = _form(
        [FormField(id="depth", name="Глубина", type="number"),
         FormField(id="color", name="Цвет", type="text")],
        required=["depth", "color"],
    )
    assert cv.sampled({"depth": 1, "color": "серый"}, form) is True
    assert cv.sampled({"depth": 1}, form) is False
    assert cv.sampled({"depth": 1, "color": "  "}, form) is False


def test_empty_sampled_rule_is_satisfied() -> None:
    form = _form([FormField(id="depth", name="Глубина", type="number")])
    assert cv.sampled({}, form) is True
