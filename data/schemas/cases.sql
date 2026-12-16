-- Отчёты о подаче, извлечённые моделью из сообщений. Лежат в той же базе, что и messages.
-- Ключ включает модель и версию промпта: новая версия пишется рядом и старую не затирает.
CREATE TABLE IF NOT EXISTS cases (
    source         TEXT    NOT NULL,
    chat           TEXT    NOT NULL,
    msg_id         INTEGER NOT NULL,  -- по этим трём полям находится исходное сообщение
    model          TEXT    NOT NULL,
    prompt_version TEXT    NOT NULL,
    is_report      INTEGER NOT NULL,  -- 0: модель решила, что это не отчёт, остальные поля пустые
    country        TEXT,
    city           TEXT,              -- город визового центра из etl/slots/cities.py
    submit         TEXT,              -- дата подачи, ISO 8601
    ready          TEXT,              -- день, когда паспорт можно забрать
    event          TEXT,              -- какое событие взято за готовность
    delivered      TEXT,              -- курьер привёз паспорт, в срок не входит
    refused        INTEGER NOT NULL,
    rejected       TEXT    NOT NULL,  -- JSON: что код не принял и почему
    answer         TEXT    NOT NULL,  -- JSON: ответ модели с цитатами, как пришёл
    PRIMARY KEY (source, chat, msg_id, model, prompt_version)
);
