-- =====================================================================
-- Схема БД десктоп-части, v4
-- PostgreSQL 14+ / PostGIS 3
--
-- Запуск:  psql -U postgres -d geofield -v ON_ERROR_STOP=1 -f schema_v4.sql
--
-- Десктоп-часть — сервер лагеря для мобильного приложения по ТЗ заказчика
-- («Техническое задание на разработку мобильного приложения…», v0.1 и v0.2).
-- Требования мобильного ТЗ приоритетнее «Сурок-Гео»; «Сурок-Гео» — источник
-- идей только там, где ТЗ молчит.
--
-- v4 по сравнению с v3:
--   * проект создаётся и на десктопе, и на телефоне; структура проекта (контур,
--     сеть, точки, справочники, формы) на телефоне задаётся только при создании:
--     первая выгрузка с телефона — структура с телефона; дальше хозяин структуры —
--     сервер (повторный пакет с не более новой structure_version структуру не меняет);
--     на телефон структура всегда уходит с сервера;
--   * контур участка и параметры сети (planning.contour, planning.grid);
--     имена точек «УЧАСТОК-ПРОФИЛЬ-ПИКЕТ»;
--   * системы координат: WGS 84 (градусы), WGS 84 UTM, ГСК-2011;
--   * режим проекта, код-пароль, интервал трека (объектив камеры — настройка телефона);
--   * статус точки: проектная / отобрана (критерий выполнен) / отбор невозможен;
--   * общий список исполнителей сервера (project.employee) уходит на телефоны;
--     кто участвует в проекте — project.project_employee (многие ко многим);
--     исполнитель с устройством не связан;
--   * телефон идентифицируется сам (accounts.device); неизвестный исполнитель с телефона
--     сразу заводится в project.employee со статусом pending; решение: подтвердить
--     (добавить как нового) или заменить существующим (project.employee_alias);
--   * executors в полевых данных — uuid[] ID исполнителей; ФИО хранится только в employee;
--   * между модулями — настоящие внешние ключи (раздел «Внешние ключи между модулями»);
--   * телефон привязан к серверу и проектам, учётная запись необязательна;
--   * конфликты: по полевым данным приоритет у телефона, проигравшие значения
--     сохраняются в field_data.sync_conflict; слияние трёхстороннее по истории
--     версий field_data.record_history (разные поля объединяются, одно поле — телефон);
--   * пакет проекта (sync.project_package) — единый формат обмена файлом и по API;
--   * УЧЁТ ПРОБ ОТЛОЖЕН до поддержки в мобильном приложении: таблиц sample,
--     sample_stage_history, xrf_protocol, registry, label_batch, label_number,
--     sample_type_config здесь нет (см. schema_v3.sql как заготовку).
--
-- Соглашения:
--   * Одна схема PostgreSQL на модуль: accounts, project, planning, field_data,
--     reports, sync, platform.
--   * Схемы — пространства имён модулей одного приложения. Внешние ключи стоят и
--     между модулями: внутри таблиц и в разделе «Внешние ключи между модулями»
--     (там же — какие ссылки «→ схема.таблица» оставлены без FK и почему).
--   * Изменчивое — в данных: состав карточки (form_definition.fields), справочники.
--   * Координаты только в WGS 84 (SRID 4326); UTM и ГСК-2011 считаются при выводе.
--   * Записи, созданные на телефоне, имеют UUID, сгенерированный телефоном.
--   * server_seq — сквозной номер изменения для синхронизации.
-- =====================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA accounts;
CREATE SCHEMA project;
CREATE SCHEMA planning;
CREATE SCHEMA field_data;
CREATE SCHEMA reports;
CREATE SCHEMA sync;
CREATE SCHEMA platform;

-- ---------------------------------------------------------------------
-- Общий механизм синхронизации
-- ---------------------------------------------------------------------
CREATE SEQUENCE sync.server_seq;

CREATE FUNCTION sync.touch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.server_seq := nextval('sync.server_seq');
    IF TG_OP = 'UPDATE' THEN NEW.updated_at := now(); END IF;
    RETURN NEW;
END $$;

-- Кто внёс изменение: телефон или десктоп (для правил конфликтов)
CREATE TYPE sync.change_source AS ENUM ('phone', 'desktop');

-- =====================================================================
-- ACCOUNTS — Identity & Access (generic)
-- Права: роль × бизнес-элемент × действие → own | all.
-- Касается только пользователей веб-интерфейса десктопа. На телефоне входа
-- по логину нет: исполнители вводят ФИО (мобильное ТЗ, раздел 5).
-- =====================================================================

CREATE TYPE accounts.access_scope AS ENUM ('own', 'all');

CREATE TABLE accounts.role (
    id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,
    name        text NOT NULL,
    description text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE accounts.business_element (
    id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,
    name        text NOT NULL,
    context     text NOT NULL CHECK (context IN ('accounts', 'project', 'planning', 'field_data', 'reports', 'sync', 'platform')),
    actions     text[] NOT NULL CHECK (array_length(actions, 1) >= 1),
    description text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE accounts.access_rule (
    role_id     smallint NOT NULL REFERENCES accounts.role(id) ON DELETE CASCADE,
    element_id  smallint NOT NULL REFERENCES accounts.business_element(id) ON DELETE CASCADE,
    action      text NOT NULL CHECK (action ~ '^[a-z_]+$'),
    scope       accounts.access_scope NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (role_id, element_id, action)
);

CREATE FUNCTION accounts.check_rule_action() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM accounts.business_element e
                   WHERE e.id = NEW.element_id AND NEW.action = ANY (e.actions)) THEN
        RAISE EXCEPTION 'Действие «%» не определено для элемента %', NEW.action, NEW.element_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER access_rule_action_check BEFORE INSERT OR UPDATE ON accounts.access_rule
    FOR EACH ROW EXECUTE FUNCTION accounts.check_rule_action();

CREATE TABLE accounts.user_account (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    login          text NOT NULL UNIQUE,
    password_hash  text NOT NULL,
    role_id        smallint NOT NULL REFERENCES accounts.role(id),
    must_change_pw boolean NOT NULL DEFAULT true,
    is_active      boolean NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE accounts.device (              -- телефон, сопряжённый с сервером лагеря
    id           uuid PRIMARY KEY,          -- генерирует телефон
    label        text NOT NULL,             -- «Пара №2», «Redmi Иванова»
    model        text,
    app_version  text,
    token_hash   text UNIQUE,                -- NULL до сопряжения: UUID-only (TOFU) заводит строку без токена
    paired_at    timestamptz NOT NULL DEFAULT now(),
    revoked_at   timestamptz,
    user_id      uuid REFERENCES accounts.user_account(id) ON DELETE SET NULL  -- чей телефон; задаёт только сервер, не телефон
);

CREATE TABLE accounts.login_qr (            -- вход геолога в веб по QR с сопряжённого телефона
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nonce_hash          text NOT NULL UNIQUE,
    expires_at          timestamptz NOT NULL,
    confirmed_by_device uuid REFERENCES accounts.device(id),
    employee_id         uuid,                 -- → project.employee: кого выбрали на телефоне при входе
    confirmed_at        timestamptz
);

-- =====================================================================
-- PROJECT (supporting): проект, настройки,
-- сотрудники десктопа, справочники, форма карточки (формат задаёт core)
-- =====================================================================

CREATE TYPE project.crs_kind       AS ENUM ('WGS84_DEG', 'WGS84_UTM', 'GSK2011');
CREATE TYPE project.route_mode     AS ENUM ('geochemical', 'geological');
CREATE TYPE project.dict_kind      AS ENUM ('field_values', 'not_sampled_reason');
CREATE TYPE project.form_scope     AS ENUM ('sampling_point', 'observation_point');

CREATE TABLE project.project (
    id                  uuid PRIMARY KEY,                 -- генерирует тот, кто создал проект
    name                text NOT NULL,
    mode                project.route_mode NOT NULL,      -- ТЗ, раздел 3
    site_name           text NOT NULL,                    -- название участка (UCH) — начало имён точек
    crs                 project.crs_kind NOT NULL DEFAULT 'WGS84_UTM',
    utm_zone            smallint CHECK (utm_zone BETWEEN 1 AND 60),
    timezone            text NOT NULL,                    -- в нём показываются/выгружаются времена (хранятся в UTC)
    work_day_start      time NOT NULL DEFAULT '07:00',     -- начало рабочего дня (пояс проекта) для подтверждения исполнителей; настраивается
    track_interval_s    integer NOT NULL DEFAULT 5 CHECK (track_interval_s > 0),   -- интервал сохранения трека
    edit_code_hash      text,                             -- код-пароль на изменение структуры
    created_on          sync.change_source NOT NULL,      -- где создан (справка)
    structure_version   integer NOT NULL DEFAULT 1,       -- растёт при каждом изменении структуры на сервере
    -- необязательное: идеи «Сурок-Гео» для десктопа, телефону не нужны
    geobank_code        text CHECK (geobank_code ~ '^[A-Za-z0-9]+$'),
    enterprise          text,
    squad               text,
    deviation_radius_m  numeric(8,2),                     -- допуск отклонения от проектной точки
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    server_seq          bigint NOT NULL DEFAULT 0,
    CONSTRAINT utm_zone_required CHECK (crs <> 'WGS84_UTM' OR utm_zone IS NOT NULL)
);

CREATE TYPE project.employee_status AS ENUM ('pending', 'confirmed');

CREATE TABLE project.employee (              -- общий список исполнителей сервера (на все проекты)
    id                uuid PRIMARY KEY,         -- генерирует сервер; у исполнителя с телефона — UUID с телефона,
                                                -- чтобы записи с этим ID связались сами
    full_name         text NOT NULL,
    position          text,
    user_id           uuid,                     -- → accounts.user_account: вход в веб (необязательно)
    added_from_device uuid,                     -- → accounts.device: с какого телефона пришёл (NULL — вручную)
    status            project.employee_status NOT NULL DEFAULT 'confirmed',
        -- pending   — пришёл с телефона, ждёт решения: подтвердить или заменить существующим
        -- confirmed — в списке
    is_active         boolean NOT NULL DEFAULT true,   -- false — не предлагается на телефонах, данные остаются
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    server_seq        bigint NOT NULL DEFAULT 0          -- список уходит на телефоны
);
CREATE UNIQUE INDEX employee_one_per_user ON project.employee (user_id) WHERE user_id IS NOT NULL;
CREATE INDEX employee_pending ON project.employee (status) WHERE status = 'pending';

CREATE TABLE project.project_employee (      -- кто из общего списка участвует в проекте
    project_id   uuid NOT NULL REFERENCES project.project(id) ON DELETE CASCADE,
    employee_id  uuid NOT NULL REFERENCES project.employee(id) ON DELETE CASCADE,
    added_at     timestamptz NOT NULL DEFAULT now(),
    removed_at   timestamptz,                -- исключён из проекта (строка остаётся, чтобы удаление дошло до телефонов)
    updated_at   timestamptz NOT NULL DEFAULT now(),
    server_seq   bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (project_id, employee_id)
);
CREATE INDEX project_employee_by_employee ON project.project_employee (employee_id);

-- Исполнитель, заведённый на телефоне и при синхронизации заменённый существующим из списка.
-- Замена: строка pending-исполнителя удаляется, его ID становится alias_id.
-- Полевые данные не переписываются: ID в executors = alias_id читается как employee_id.
-- Соответствие уходит на телефоны, чтобы они дальше выбирали исполнителя из списка.
-- Замену можно отменить — удалить строку и вернуть исполнителя в список.
CREATE TABLE project.employee_alias (
    alias_id     uuid PRIMARY KEY,            -- UUID исполнителя с телефона
    employee_id  uuid NOT NULL REFERENCES project.employee(id) ON DELETE CASCADE,
    alias_name   text NOT NULL,               -- ФИО, как было на телефоне
    from_device  uuid,                        -- → accounts.device
    created_by   uuid,                        -- → accounts.user_account
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    server_seq   bigint NOT NULL DEFAULT 0
);
CREATE INDEX employee_alias_employee ON project.employee_alias (employee_id);

CREATE TABLE project.dictionary (            -- справочники для кодового ввода и причин
    id          uuid PRIMARY KEY,                        -- генерирует создатель проекта (телефон или десктоп)
    project_id  uuid NOT NULL REFERENCES project.project(id) ON DELETE CASCADE,
    name        text NOT NULL,               -- «Литология»; поле формы ссылается на справочник по id
    kind        project.dict_kind NOT NULL,
    is_enabled  boolean NOT NULL DEFAULT true,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    server_seq  bigint NOT NULL DEFAULT 0
);

CREATE TABLE project.dictionary_value (
    id            uuid PRIMARY KEY,                        -- генерирует создатель проекта (телефон или десктоп)
    dictionary_id uuid NOT NULL REFERENCES project.dictionary(id) ON DELETE CASCADE,
    code          text,                       -- код для быстрого ввода (может не быть)
    value         text NOT NULL,
    sort_order    integer NOT NULL DEFAULT 0,
    is_enabled    boolean NOT NULL DEFAULT true,
    updated_at    timestamptz NOT NULL DEFAULT now(),
    server_seq    bigint NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX dictionary_code_uq ON project.dictionary_value (dictionary_id, code) WHERE code IS NOT NULL;

CREATE TABLE project.form_definition (       -- состав карточки (формат — field_data.contracts.FormDefinition)
    id           uuid PRIMARY KEY,                        -- генерирует создатель проекта (телефон или десктоп)
    project_id   uuid NOT NULL REFERENCES project.project(id) ON DELETE CASCADE,
    scope        project.form_scope NOT NULL,
    version_no   integer NOT NULL,
    fields       jsonb NOT NULL CHECK (jsonb_typeof(fields) = 'array'),
        -- [{"id":"depth","name":"Глубина отбора","type":"number","required":true,"order":1},
        --  {"id":"color","name":"Цвет пробы","type":"list","options":["Коричневый","Светло-коричневый"],
        --   "allow_custom":true,"order":2}, ...]
    sampled_rule jsonb NOT NULL DEFAULT '{"required":[]}',   -- критерий «проба отобрана»
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    server_seq   bigint NOT NULL DEFAULT 0,
    UNIQUE (project_id, scope, version_no)
);

-- =====================================================================
-- PLANNING (supporting): контур, сеть, профили, проектные точки,
-- назначения, карты, треки
-- =====================================================================

CREATE TYPE planning.contour_source AS ENUM ('GPX', 'KML', 'KMZ');
CREATE TYPE planning.point_origin   AS ENUM ('grid', 'xlsx');
CREATE TYPE planning.track_source   AS ENUM ('phone', 'upload');

CREATE TABLE planning.contour (              -- ТЗ 4.2
    id          uuid PRIMARY KEY,
    project_id  uuid NOT NULL,               -- → project.project
    geom        geometry(MultiPolygon, 4326) NOT NULL CHECK (ST_IsValid(geom)),
    source      planning.contour_source NOT NULL,
    source_file text,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    server_seq  bigint NOT NULL DEFAULT 0
);

CREATE TABLE planning.grid (                 -- ТЗ 4.3–4.4: параметры сети
    id               uuid PRIMARY KEY,
    project_id       uuid NOT NULL,          -- → project.project
    contour_id       uuid NOT NULL REFERENCES planning.contour(id),
    profile_step_m   numeric(10,2) NOT NULL CHECK (profile_step_m > 0),
    picket_step_m    numeric(10,2) NOT NULL CHECK (picket_step_m > 0),
    azimuth_deg      numeric(6,3)  NOT NULL CHECK (azimuth_deg >= 0 AND azimuth_deg < 360),
    start_point      geometry(Point, 4326) NOT NULL,
    first_profile_no integer NOT NULL DEFAULT 1,
    first_picket_no  integer NOT NULL DEFAULT 1,
    number_digits    smallint NOT NULL DEFAULT 3,   -- «010», «056»
    algorithm_version text NOT NULL,                -- версия алгоритма построения (общие эталонные тесты)
    confirmed_at     timestamptz,                   -- сеть подтверждена, точки созданы
    area_m2          numeric(14,2),                 -- статистика (ТЗ 4.4)
    profiles_count   integer,
    points_count     integer,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    server_seq       bigint NOT NULL DEFAULT 0
);

CREATE TABLE planning.profile_upload (       -- альтернатива сети: точки из XLSX
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id    uuid NOT NULL,
    original_name text NOT NULL,
    storage_path  text NOT NULL,
    sha256        char(64) NOT NULL,         -- адрес блоба в files/<sha256> (content-addressing)
    size_bytes    bigint NOT NULL,
    uploaded_by   uuid NOT NULL,             -- → accounts.user_account
    uploaded_at   timestamptz NOT NULL DEFAULT now(),
    rows_loaded   integer NOT NULL DEFAULT 0,
    errors        jsonb NOT NULL DEFAULT '[]'
);

CREATE TABLE planning.profile (
    id          uuid PRIMARY KEY,
    project_id  uuid NOT NULL,               -- → project.project
    grid_id     uuid REFERENCES planning.grid(id),
    upload_id   uuid REFERENCES planning.profile_upload(id),
    profile_no  integer NOT NULL,
    name        text NOT NULL,               -- «010»
    updated_at  timestamptz NOT NULL DEFAULT now(),
    deleted_at  timestamptz,
    server_seq  bigint NOT NULL DEFAULT 0,
    UNIQUE (project_id, profile_no),
    CHECK (num_nonnulls(grid_id, upload_id) = 1)
);

CREATE TABLE planning.planned_point (
    id          uuid PRIMARY KEY,
    profile_id  uuid NOT NULL REFERENCES planning.profile(id),
    project_id  uuid NOT NULL,               -- → project.project
    name        text NOT NULL,               -- «UCH-010-056»
    profile_no  integer NOT NULL,
    picket_no   integer NOT NULL,
    origin      planning.point_origin NOT NULL,
    geom        geometry(Point, 4326) NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    deleted_at  timestamptz,
    server_seq  bigint NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX planned_point_name_uq ON planning.planned_point (project_id, name) WHERE deleted_at IS NULL;
CREATE INDEX planned_point_gix ON planning.planned_point USING gist (geom);

CREATE TABLE planning.assignment (           -- возможность десктопа; телефон без сервера её не использует
    profile_id  uuid NOT NULL REFERENCES planning.profile(id) ON DELETE CASCADE,
    device_id   uuid NOT NULL,               -- → accounts.device: задание выдаётся телефону маршрутной пары
    assigned_by uuid NOT NULL,               -- → accounts.user_account
    assigned_at timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    server_seq  bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (profile_id, device_id)
);

CREATE TABLE planning.basemap (              -- необязательно: телефон умеет скачивать подложки сам
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id   uuid NOT NULL,
    name         text NOT NULL,
    format       text NOT NULL CHECK (format IN ('MBTiles', 'PMTiles')),
    storage_path text NOT NULL,
    sha256       char(64) NOT NULL,          -- адрес блоба в files/<sha256> (content-addressing)
    size_bytes   bigint NOT NULL,
    extent       geometry(Polygon, 4326),
    is_blocked   boolean NOT NULL DEFAULT false,
    sort_order   integer NOT NULL DEFAULT 0
);

CREATE TABLE planning.track (                -- ТЗ раздел 5: трек пишется всегда, с пропусками
    id             uuid PRIMARY KEY,
    project_id     uuid NOT NULL,
    device_id      uuid,                     -- → accounts.device
    work_date      date NOT NULL,
    executors    uuid[] NOT NULL DEFAULT '{}',   -- исполнители дня → project.employee (или employee_alias)
    name           text,
    source         planning.track_source NOT NULL,
    started_at     timestamptz,
    ended_at       timestamptz,
    show_on_phones boolean NOT NULL DEFAULT true,  -- «на телефоне видны все пройденные маршруты»
    updated_at     timestamptz NOT NULL DEFAULT now(),
    deleted_at     timestamptz,
    server_seq     bigint NOT NULL DEFAULT 0
);

CREATE TABLE planning.track_point (
    track_id     uuid NOT NULL REFERENCES planning.track(id) ON DELETE CASCADE,
    recorded_at  timestamptz NOT NULL,
    geom         geometry(Point, 4326) NOT NULL,
    altitude_m   real,
    h_accuracy_m real,
    PRIMARY KEY (track_id, recorded_at)
);

-- =====================================================================
-- FIELD_DATA (core): документирование точек и геологических маршрутов.
-- Учёт проб отложен до поддержки в мобильном приложении.
-- =====================================================================

CREATE TYPE field_data.record_status AS ENUM ('in_progress', 'sampled', 'not_sampled');
CREATE TYPE field_data.fact_source   AS ENUM ('gps', 'map');
CREATE TYPE field_data.route_status  AS ENUM ('processing', 'moderation', 'closed');
CREATE TYPE field_data.media_kind    AS ENUM ('photo', 'audio');
CREATE TYPE field_data.upload_status AS ENUM ('pending', 'complete', 'failed');

CREATE TABLE field_data.sampling_record (    -- карточка точки опробования (ТЗ 4.5, 5)
    id                 uuid PRIMARY KEY,      -- генерирует телефон
    project_id         uuid NOT NULL,         -- → project.project
    planned_point_id   uuid NOT NULL,         -- → planning.planned_point
    sample_no          integer NOT NULL DEFAULT 1,   -- номер отбора (заполняется автоматически)
    status             field_data.record_status NOT NULL DEFAULT 'in_progress',
        -- in_progress — карточка начата, критерий не выполнен (точка красная)
        -- sampled     — критерий sampled_rule выполнен (жёлтая)
        -- not_sampled — отбор невозможен (фиолетовая)
    not_sampled_reason text,                   -- выбранная или введённая причина
    form_definition_id uuid NOT NULL,          -- → project.form_definition
    "values"           jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof("values") = 'object'),
    executors          uuid[] NOT NULL DEFAULT '{}',   -- исполнители → project.employee (или employee_alias)
    documented_at      timestamptz NOT NULL,   -- время документирования (часы телефона)
    geom_fact          geometry(Point, 4326),  -- фактическое место отбора; проектное — в planned_point
    fact_source        field_data.fact_source,
    altitude_m         real,
    h_accuracy_m       real,
    v_accuracy_m       real,
    device_id          uuid,                   -- → accounts.device
    -- для правила конфликтов
    last_source        sync.change_source NOT NULL DEFAULT 'phone',
    record_version     integer NOT NULL DEFAULT 1,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    server_seq         bigint NOT NULL DEFAULT 0,
    CHECK (status <> 'not_sampled' OR not_sampled_reason IS NOT NULL),
    UNIQUE (planned_point_id, sample_no)
);
CREATE INDEX sampling_record_executors_gin ON field_data.sampling_record USING gin (executors);
CREATE INDEX sampling_record_values_gin ON field_data.sampling_record USING gin ("values");

CREATE TABLE field_data.georoute (           -- геологический маршрут; требования ТЗ ещё не утверждены
    id           uuid PRIMARY KEY,
    project_id   uuid NOT NULL,
    device_id    uuid,                       -- → accounts.device
    executors    uuid[] NOT NULL DEFAULT '{}',   -- → project.employee (или employee_alias)
    route_no     text NOT NULL,
    route_date   date NOT NULL,
    status       field_data.route_status NOT NULL DEFAULT 'processing',  -- проверка на десктопе
    weather      text,
    goal         text,
    conclusions  text,
    last_source  sync.change_source NOT NULL DEFAULT 'phone',
    record_version integer NOT NULL DEFAULT 1,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    server_seq   bigint NOT NULL DEFAULT 0,
    UNIQUE (project_id, route_no)
);

CREATE TABLE field_data.observation_point (
    id                 uuid PRIMARY KEY,
    georoute_id        uuid NOT NULL REFERENCES field_data.georoute(id) ON DELETE CASCADE,
    point_no           integer NOT NULL,
    form_definition_id uuid NOT NULL,          -- → project.form_definition (scope = observation_point)
    "values"           jsonb NOT NULL DEFAULT '{}',
    description        text,                   -- описание, в т. ч. надиктованное голосом
    executors          uuid[] NOT NULL DEFAULT '{}',   -- → project.employee (или employee_alias); пусто — как у маршрута
    documented_at      timestamptz NOT NULL,
    geom               geometry(Point, 4326),
    fact_source        field_data.fact_source,  -- gps или поставлена вручную на карте
    altitude_m         real,
    h_accuracy_m       real,
    v_accuracy_m       real,
    last_source        sync.change_source NOT NULL DEFAULT 'phone',
    record_version     integer NOT NULL DEFAULT 1,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    server_seq         bigint NOT NULL DEFAULT 0,
    UNIQUE (georoute_id, point_no)
);

CREATE TABLE field_data.media (              -- фото и аудио (ТЗ раздел 5, «Фотографии»)
    id                   uuid PRIMARY KEY,
    project_id           uuid NOT NULL,
    sampling_record_id   uuid REFERENCES field_data.sampling_record(id),
    observation_point_id uuid REFERENCES field_data.observation_point(id),
    kind                 field_data.media_kind NOT NULL,
    seq_no               integer NOT NULL,     -- порядковый номер фото на точке
    file_name            text NOT NULL,        -- как назвал телефон: «Кедровый-01-001_Иванов_(1).jpg»
    executor_id          uuid,                 -- → project.employee (или employee_alias); ФИО — в имени файла
    storage_path         text,
    sha256               char(64) NOT NULL,
    size_bytes           bigint NOT NULL,
    taken_at             timestamptz,
    geom                 geometry(Point, 4326),  -- геопривязка фото
    caption              text,
    upload               field_data.upload_status NOT NULL DEFAULT 'pending',
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    server_seq           bigint NOT NULL DEFAULT 0,
    CHECK (num_nonnulls(sampling_record_id, observation_point_id) = 1)
);

CREATE TABLE field_data.sync_conflict (      -- проигравшие значения при слиянии
    id            bigserial PRIMARY KEY,
    project_id    uuid NOT NULL,
    entity        text NOT NULL,             -- 'sampling_record', 'observation_point', 'georoute', 'track', 'media'
    entity_id     uuid NOT NULL,
    field         text,                      -- поле; NULL — вся запись
    kept_value    jsonb,
    kept_source   sync.change_source NOT NULL,
    lost_value    jsonb,
    lost_source   sync.change_source NOT NULL,
    rule          text NOT NULL DEFAULT 'field_data_phone_wins',   -- пока единственное правило
    occurred_at   timestamptz NOT NULL DEFAULT now(),
    reviewed_by   uuid,                      -- → accounts.user_account
    reviewed_at   timestamptz
);
CREATE INDEX sync_conflict_open_idx ON field_data.sync_conflict (project_id) WHERE reviewed_at IS NULL;

-- История версий полевых записей: снимок записи на каждую версию.
-- Нужна для трёхстороннего слияния: телефон присылает изменение и версию, от которой правил
-- (base_version); сервер берёт её снимок отсюда и сравнивает, какие поля поменял телефон,
-- а какие — десктоп. Заодно это полная история карточки: кто, когда и что менял.
-- Заполняется триггером, код в неё не пишет.
CREATE TABLE field_data.record_history (
    id              bigserial PRIMARY KEY,
    project_id      uuid NOT NULL,
    entity          text NOT NULL CHECK (entity IN ('sampling_record', 'observation_point', 'georoute')),
    entity_id       uuid NOT NULL,
    record_version  integer NOT NULL,
    snapshot        jsonb NOT NULL,            -- значения записи в этой версии (без служебных полей)
    source          sync.change_source NOT NULL,   -- кто сделал изменение: телефон или десктоп
    device_id       uuid,                      -- → accounts.device
    user_id         uuid,                      -- → accounts.user_account (правка на десктопе)
    changed_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (entity, entity_id, record_version)
);
CREATE INDEX record_history_project_idx ON field_data.record_history (project_id, changed_at);

-- Пишет снимок при создании записи и при каждом росте record_version.
-- Пользователя веба приложение передаёт через SET LOCAL app.user_id = '<uuid>'.
CREATE FUNCTION field_data.write_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    snap jsonb;
    proj uuid;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.record_version = OLD.record_version THEN
        RETURN NEW;
    END IF;
    snap := to_jsonb(NEW) - 'server_seq' - 'updated_at' - 'created_at';
    IF TG_TABLE_NAME = 'observation_point' THEN
        SELECT g.project_id INTO proj FROM field_data.georoute g WHERE g.id = NEW.georoute_id;
    ELSE
        proj := (to_jsonb(NEW) ->> 'project_id')::uuid;
    END IF;
    INSERT INTO field_data.record_history
        (project_id, entity, entity_id, record_version, snapshot, source, device_id, user_id)
    VALUES (proj, TG_TABLE_NAME, NEW.id, NEW.record_version, snap, NEW.last_source,
            (to_jsonb(NEW) ->> 'device_id')::uuid,
            NULLIF(current_setting('app.user_id', true), '')::uuid)
    ON CONFLICT (entity, entity_id, record_version) DO NOTHING;
    RETURN NEW;
END $$;

CREATE TRIGGER write_history AFTER INSERT OR UPDATE ON field_data.sampling_record
    FOR EACH ROW EXECUTE FUNCTION field_data.write_history();
CREATE TRIGGER write_history AFTER INSERT OR UPDATE ON field_data.observation_point
    FOR EACH ROW EXECUTE FUNCTION field_data.write_history();
CREATE TRIGGER write_history AFTER INSERT OR UPDATE ON field_data.georoute
    FOR EACH ROW EXECUTE FUNCTION field_data.write_history();

-- =====================================================================
-- REPORTS (supporting): сформированные файлы
-- =====================================================================

CREATE TABLE reports.generated_file (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id  uuid NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('project_export', 'points_xlsx', 'shp', 'gpkg', 'gpx',
                                              'journal_docx', 'grid_xlsx', 'stats')),
    params      jsonb NOT NULL DEFAULT '{}',
    file_path   text NOT NULL,
    created_by  uuid NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- =====================================================================
-- SYNC: обмен с телефонами по API и файлом (единый формат — пакет проекта)
-- =====================================================================

CREATE TABLE sync.device_project (           -- какие проекты есть на телефоне
    device_id   uuid NOT NULL,               -- → accounts.device
    project_id  uuid NOT NULL,               -- → project.project
    added_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (device_id, project_id)
);

CREATE TABLE sync.device_state (
    device_id      uuid PRIMARY KEY,         -- → accounts.device
    last_pull_seq  bigint NOT NULL DEFAULT 0,
    last_push_at   timestamptz,
    last_seen_at   timestamptz
);

CREATE TABLE sync.received_change (          -- идемпотентность приёма
    change_id    uuid PRIMARY KEY,
    device_id    uuid NOT NULL,
    entity       text NOT NULL,
    received_at  timestamptz NOT NULL DEFAULT now(),
    result       text NOT NULL CHECK (result IN ('accepted', 'rejected', 'merged')),
    reason       text
);

CREATE TABLE sync.project_package (          -- пакет проекта: USB-файл или пакет API
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id      uuid NOT NULL,
    direction       text NOT NULL CHECK (direction IN ('import', 'export')),
    channel         text NOT NULL CHECK (channel IN ('file', 'api')),
    format_version  text NOT NULL,           -- версия JSON-схемы пакета (общая с мобильным приложением)
    device_id       uuid,                    -- → accounts.device
    file_path       text,
    structure_version integer,               -- версия структуры проекта в пакете
    result          jsonb NOT NULL DEFAULT '{}',   -- сколько принято, отклонено, конфликтов
    created_by      uuid,                    -- → accounts.user_account
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- =====================================================================
-- PLATFORM: аудит, резервные копии, фоновые задачи
-- =====================================================================

-- Журнал действий. Версии полевых записей сюда НЕ пишутся — они в field_data.record_history.
-- Экран «Журнал» показывает обе таблицы одной лентой.
CREATE TABLE platform.audit_event (
    id          bigserial PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    user_id     uuid,
    device_id   uuid,
    project_id  uuid,
    event_type  text NOT NULL,
    entity_type text,
    entity_id   uuid,
    old_value   jsonb,
    new_value   jsonb
);
CREATE INDEX audit_event_filter_idx ON platform.audit_event (project_id, at DESC);

CREATE TABLE platform.backup (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id    uuid,
    kind          text NOT NULL CHECK (kind IN ('manual', 'nightly', 'before_operation')),
    includes_maps boolean NOT NULL DEFAULT false,
    path          text NOT NULL,
    size_bytes    bigint,
    sha256        char(64),
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE platform.job (
    id          bigserial PRIMARY KEY,
    kind        text NOT NULL,
    payload     jsonb NOT NULL DEFAULT '{}',
    status      text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    progress    smallint NOT NULL DEFAULT 0,
    result_path text,
    error       text,
    created_by  uuid,
    created_at  timestamptz NOT NULL DEFAULT now(),
    started_at  timestamptz,
    finished_at timestamptz
);
CREATE INDEX job_queue_idx ON platform.job (id) WHERE status = 'queued';

-- ---------------------------------------------------------------------
-- Внешние ключи между модулями
-- ---------------------------------------------------------------------
-- Модули — папки одного приложения с одной базой, поэтому целостность держит БД.
-- Без внешнего ключа намеренно оставлены:
--   * executors (uuid[]) и media.executor_id — ID может быть соответствием из
--     project.employee_alias, а не строкой employee; разрешается функцией приложения;
--   * field_data.record_history и platform.* (аудит, копии, задачи) — журналы
--     должны переживать удаление того, о чём пишут;
--   * sync_conflict.entity_id, audit_event.entity_id — ссылаются на разные таблицы.
-- Удаление проекта каскадно удаляет его данные (перед этим делается резервная копия).
-- Проектную точку с записями отбора и использованную версию формы удалить нельзя.

ALTER TABLE accounts.login_qr ADD CONSTRAINT login_qr_employee_id_fkey
    FOREIGN KEY (employee_id) REFERENCES project.employee(id) ON DELETE SET NULL;
ALTER TABLE project.employee ADD CONSTRAINT employee_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES accounts.user_account(id) ON DELETE SET NULL;
ALTER TABLE project.employee ADD CONSTRAINT employee_added_from_device_fkey
    FOREIGN KEY (added_from_device) REFERENCES accounts.device(id) ON DELETE SET NULL;
ALTER TABLE project.employee_alias ADD CONSTRAINT employee_alias_from_device_fkey
    FOREIGN KEY (from_device) REFERENCES accounts.device(id) ON DELETE SET NULL;
ALTER TABLE project.employee_alias ADD CONSTRAINT employee_alias_created_by_fkey
    FOREIGN KEY (created_by) REFERENCES accounts.user_account(id) ON DELETE SET NULL;
ALTER TABLE planning.contour ADD CONSTRAINT contour_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.grid ADD CONSTRAINT grid_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.profile_upload ADD CONSTRAINT profile_upload_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.profile_upload ADD CONSTRAINT profile_upload_uploaded_by_fkey
    FOREIGN KEY (uploaded_by) REFERENCES accounts.user_account(id);
ALTER TABLE planning.profile ADD CONSTRAINT profile_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.planned_point ADD CONSTRAINT planned_point_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.assignment ADD CONSTRAINT assignment_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id);
ALTER TABLE planning.assignment ADD CONSTRAINT assignment_assigned_by_fkey
    FOREIGN KEY (assigned_by) REFERENCES accounts.user_account(id);
ALTER TABLE planning.basemap ADD CONSTRAINT basemap_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.track ADD CONSTRAINT track_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE planning.track ADD CONSTRAINT track_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id);
ALTER TABLE field_data.sampling_record ADD CONSTRAINT sampling_record_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE field_data.sampling_record ADD CONSTRAINT sampling_record_planned_point_id_fkey
    FOREIGN KEY (planned_point_id) REFERENCES planning.planned_point(id);
ALTER TABLE field_data.sampling_record ADD CONSTRAINT sampling_record_form_definition_id_fkey
    FOREIGN KEY (form_definition_id) REFERENCES project.form_definition(id);
ALTER TABLE field_data.sampling_record ADD CONSTRAINT sampling_record_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id);
ALTER TABLE field_data.georoute ADD CONSTRAINT georoute_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE field_data.georoute ADD CONSTRAINT georoute_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id);
ALTER TABLE field_data.observation_point ADD CONSTRAINT observation_point_form_definition_id_fkey
    FOREIGN KEY (form_definition_id) REFERENCES project.form_definition(id);
ALTER TABLE field_data.media ADD CONSTRAINT media_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE field_data.sync_conflict ADD CONSTRAINT sync_conflict_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE field_data.sync_conflict ADD CONSTRAINT sync_conflict_reviewed_by_fkey
    FOREIGN KEY (reviewed_by) REFERENCES accounts.user_account(id) ON DELETE SET NULL;
ALTER TABLE reports.generated_file ADD CONSTRAINT generated_file_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE reports.generated_file ADD CONSTRAINT generated_file_created_by_fkey
    FOREIGN KEY (created_by) REFERENCES accounts.user_account(id);
ALTER TABLE sync.device_project ADD CONSTRAINT device_project_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id) ON DELETE CASCADE;
ALTER TABLE sync.device_project ADD CONSTRAINT device_project_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE sync.device_state ADD CONSTRAINT device_state_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id) ON DELETE CASCADE;
ALTER TABLE sync.received_change ADD CONSTRAINT received_change_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id);
ALTER TABLE sync.project_package ADD CONSTRAINT project_package_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES project.project(id) ON DELETE CASCADE;
ALTER TABLE sync.project_package ADD CONSTRAINT project_package_device_id_fkey
    FOREIGN KEY (device_id) REFERENCES accounts.device(id) ON DELETE SET NULL;
ALTER TABLE sync.project_package ADD CONSTRAINT project_package_created_by_fkey
    FOREIGN KEY (created_by) REFERENCES accounts.user_account(id) ON DELETE SET NULL;

-- ---------------------------------------------------------------------
-- Триггеры server_seq
-- ---------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'project.project', 'project.employee', 'project.project_employee', 'project.employee_alias', 'project.dictionary', 'project.dictionary_value', 'project.form_definition',
        'planning.contour', 'planning.grid', 'planning.profile', 'planning.planned_point',
        'planning.assignment', 'planning.track',
        'field_data.sampling_record', 'field_data.georoute', 'field_data.observation_point',
        'field_data.media']
    LOOP
        EXECUTE format('CREATE TRIGGER sync_touch BEFORE INSERT OR UPDATE ON %s
                        FOR EACH ROW EXECUTE FUNCTION sync.touch()', t);
        EXECUTE format('CREATE INDEX ON %s (server_seq)', t);
    END LOOP;
END $$;

-- =====================================================================
-- Начальные данные прав
-- =====================================================================

INSERT INTO accounts.role (code, name, description) VALUES
    ('senior_geologist', 'Старший геолог', 'Руководитель проекта: структура проекта, контроль, выгрузки'),
    ('geologist',        'Геолог',         'Полевой исполнитель: синхронизация своего телефона, разбор исполнителей, просмотр своих данных');

INSERT INTO accounts.business_element (code, name, context, actions) VALUES
    ('user',            'Учётные записи',          'accounts',   '{read,create,update,reset_password}'),
    ('device',          'Телефоны',                'accounts',   '{read,pair,revoke}'),
    ('access_rule',     'Права ролей',             'accounts',   '{read,update}'),
    ('project',         'Проект',                  'project',    '{read,create,update,set_code}'),
    ('employee',        'Исполнители',             'project',    '{read,create,update,map}'),
    ('dictionary',      'Справочники',             'project',    '{read,update,import}'),
    ('form',            'Форма карточки',          'project',    '{read,update}'),
    ('contour',         'Контур участка',          'planning',   '{read,import}'),
    ('grid',            'Сеть опробования',        'planning',   '{read,create,confirm}'),
    ('profile',         'Профили и точки',         'planning',   '{read,import_xlsx,delete,assign}'),
    ('basemap',         'Карты-подложки',          'planning',   '{read,create,delete}'),
    ('track',           'Треки',                   'planning',   '{read,create,update}'),
    ('sampling_record', 'Карточки точек',          'field_data', '{read,update,move_point}'),
    ('georoute',        'Геологические маршруты',  'field_data', '{read,update,submit,return,close}'),
    ('sync_conflict',   'Конфликты синхронизации', 'field_data', '{read,review}'),
    ('project_package', 'Пакет проекта',           'sync',       '{import,export}'),
    ('report',          'Выгрузки',                'reports',    '{read,create}'),
    ('audit',           'История операций',        'platform',   '{read}'),
    ('backup',          'Резервные копии',         'platform',   '{read,create,restore,delete}');

INSERT INTO accounts.access_rule (role_id, element_id, action, scope)
SELECT r.id, e.id, a, 'all'
FROM accounts.role r, accounts.business_element e, unnest(e.actions) AS a
WHERE r.code = 'senior_geologist';

INSERT INTO accounts.access_rule (role_id, element_id, action, scope)
SELECT r.id, e.id, v.action, v.scope::accounts.access_scope
FROM (VALUES
    ('project',         'read',   'own'),   -- геолог видит только проекты своего исполнителя
    ('employee',        'read',   'all'),
    ('employee',        'create', 'own'),   -- «добавить как нового» — проекты только со своего телефона
    ('employee',        'map',    'own'),   -- «заменить существующим» — оба из проектов своего телефона
    ('dictionary',      'read',   'all'),
    ('form',            'read',   'all'),
    ('contour',         'read',   'all'),
    ('grid',            'read',   'all'),
    ('profile',         'read',   'all'),
    ('basemap',         'read',   'all'),
    ('track',           'read',   'own'),
    ('sampling_record', 'read',   'own'),
    ('georoute',        'read',   'own'),
    ('georoute',        'update', 'own'),
    ('georoute',        'submit', 'own'),
    ('project_package', 'import', 'own'),   -- принять проект со своего телефона
    ('report',          'read',   'own'),
    ('report',          'create', 'own')
) AS v(element, action, scope)
JOIN accounts.business_element e ON e.code = v.element
CROSS JOIN accounts.role r
WHERE r.code = 'geologist';


COMMIT;
