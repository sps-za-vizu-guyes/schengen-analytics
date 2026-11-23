-- Обезличенные сообщения из всех источников. Одна таблица на телеграм и форум.
-- Индексы лежат отдельно в messages_indexes.sql: их строят после массовой загрузки.
CREATE TABLE IF NOT EXISTS messages (
    source            TEXT    NOT NULL CHECK (source IN ('telegram', 'forum')),
    chat              TEXT    NOT NULL,  -- имя чата или ветки форума
    msg_id            INTEGER NOT NULL,  -- id сообщения внутри чата
    date              TEXT    NOT NULL,  -- ISO 8601, локальное время экспорта
    author            TEXT,              -- HMAC-псевдоним, исходный id не хранится
    reply_to          INTEGER,
    thread_id         INTEGER NOT NULL,  -- msg_id корня reply-цепочки
    segment_id        INTEGER NOT NULL,  -- msg_id первого сообщения серии автора
    is_forward        INTEGER NOT NULL,
    has_media         INTEGER NOT NULL,
    is_case_candidate INTEGER NOT NULL,  -- предфильтр перед LLM-роутером
    case_signals      TEXT    NOT NULL,  -- JSON-массив сработавших сигналов
    pii_removed       TEXT    NOT NULL,  -- JSON: сколько ПДн вырезано по типам
    text              TEXT    NOT NULL,
    PRIMARY KEY (source, chat, msg_id)
);
