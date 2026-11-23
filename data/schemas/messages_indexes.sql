-- Лента чата за период
CREATE INDEX IF NOT EXISTS idx_messages_chat_date ON messages (source, chat, date);
-- Вся reply-цепочка по корню
CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages (source, chat, thread_id);
-- Вся серия сообщений автора
CREATE INDEX IF NOT EXISTS idx_messages_segment ON messages (source, chat, segment_id);
-- Ответы на конкретное сообщение
CREATE INDEX IF NOT EXISTS idx_messages_reply_to ON messages (source, chat, reply_to)
    WHERE reply_to IS NOT NULL;
-- Всё, что писал автор, по времени: подача и результат часто в разных сообщениях
CREATE INDEX IF NOT EXISTS idx_messages_author_date ON messages (author, date);
-- Кандидаты в кейсы: их около 1% таблицы, поэтому индекс частичный
CREATE INDEX IF NOT EXISTS idx_messages_candidates ON messages (source, chat, date)
    WHERE is_case_candidate = 1;
