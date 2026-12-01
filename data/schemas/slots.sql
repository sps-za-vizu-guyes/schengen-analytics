-- Слот-трекеры: что боты публикуют о свободных слотах визовых центров и сколько до слота ждать.
-- Те же таблицы лежат готовыми в data/processed/slots/*.csv, собирает их python -m etl.slots.run.
-- Время — UTC в ISO 8601, календарный день — московский. Пустая ячейка в CSV — это NULL.

-- Одно наблюдение: пост трекера × город. Снимок состояния даёт по строке на каждый город.
CREATE TABLE IF NOT EXISTS slot_observations (
    channel       TEXT    NOT NULL,  -- имя телеграм-канала без @
    post_id       INTEGER NOT NULL,  -- номер поста в канале
    kind          TEXT    NOT NULL CHECK (kind IN ('offer', 'drop', 'snapshot')),
                                         -- offer — «есть места»; drop — итог раздачи; snapshot — снимок всех городов
    posted_at     TEXT    NOT NULL,  -- публикация поста
    observed_at   TEXT    NOT NULL,  -- момент, к которому относятся даты: у раздачи её начало, у снимка время проверки
    country       TEXT    NOT NULL,  -- страна Шенгена, код из перечисления country в case.schema.json
    operator      TEXT    NOT NULL,  -- оператор визового центра, код из vac_operator в case.schema.json
    city          TEXT,               -- название города по-русски; NULL — написание в посте не распознано
    city_raw      TEXT    NOT NULL,  -- как город написан в посте
    service       TEXT    NOT NULL CHECK (service IN ('standard', 'premium')),
                                         -- обычная подача или платный час (PRIME TIME, Premium)
    dates         TEXT,               -- свободные даты через «;», по возрастанию; NULL — дат в посте не было
    drop_minutes  INTEGER,            -- сколько минут длилась раздача; NULL — не раздача или длительность не известна
    ambiguous     INTEGER NOT NULL CHECK (ambiguous IN (0, 1)),
                                         -- 1: порядок дня и месяца в датах пришлось угадывать
    PRIMARY KEY (channel, post_id, city_raw)
);

-- Город × день. Срок до слота — сколько дней оставалось до ближайшей свободной даты.
-- Строка на канал, оператор, город, услугу и день; у снимков день без города тоже даёт строку.
CREATE TABLE IF NOT EXISTS slot_daily (
    channel             TEXT    NOT NULL,
    country             TEXT    NOT NULL,
    operator            TEXT    NOT NULL,
    city                TEXT,               -- NULL — написание города не распознано
    service             TEXT    NOT NULL CHECK (service IN ('standard', 'premium')),
    day                 TEXT    NOT NULL,  -- календарный день по Москве
    posts               INTEGER NOT NULL,  -- постов за день; 0 — города не было ни в одном снимке дня
    lead_min            INTEGER,            -- минимальный срок до слота за день; NULL — дат не было
    lead_median         REAL,               -- медиана срока по наблюдениям дня
    horizon_max         TEXT,               -- самая дальняя открытая дата: насколько вперёд открыт календарь
    snapshots           INTEGER NOT NULL,  -- снимков состояния за день у этого оператора; 0 — канал их не делает
    without_share       REAL,               -- доля снимков дня без этого города; NULL — снимков не было
    drop_minutes_median REAL                -- медиана длительности раздач за день; NULL — раздач не было
);

-- Город × неделя, с понедельника. Считается по строкам slot_daily.
CREATE TABLE IF NOT EXISTS slot_weekly (
    channel             TEXT    NOT NULL,
    country             TEXT    NOT NULL,
    operator            TEXT    NOT NULL,
    city                TEXT,               -- NULL — написание города не распознано
    service             TEXT    NOT NULL CHECK (service IN ('standard', 'premium')),
    week                TEXT    NOT NULL,  -- понедельник начала недели
    days                INTEGER NOT NULL,  -- сколько дней недели с данными
    lead_min            REAL,               -- минимум дневных сроков за неделю; NULL — дат не было
    lead_median         REAL,               -- медиана дневных минимальных сроков
    lead_max            REAL,               -- максимум дневных медиан: типичный худший день недели
    horizon_max         TEXT,               -- самая дальняя открытая дата за неделю
    without_share       REAL,               -- средняя по дням доля снимков без города; NULL — снимков не было
    drop_minutes_median REAL                -- медиана дневных медиан длительности раздач; NULL — раздач не было
);
