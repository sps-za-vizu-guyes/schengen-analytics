import {useEffect, useRef, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {
  ChatComposer,
  ChatMessage,
  ChatMessageBubble,
  ChatMessageList,
} from '@astryxdesign/core/Chat';
import {ClickableCard} from '@astryxdesign/core/ClickableCard';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {AnswerView} from './AnswerView';
import {ask} from './api';
import {EXAMPLES} from './examples';
import type {Answer} from './types';

interface Exchange {
  id: number;
  question: string;
  /** Нет, пока ответ не пришёл */
  answer?: Answer;
}

export function App() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const nextId = useRef(0);
  const lastQuestion = useRef<HTMLDivElement>(null);
  const isEmpty = exchanges.length === 0;
  const isWaiting = exchanges.some(({answer}) => !answer);
  // Память разговора: поля из последнего ответа, где они есть. Нигде, кроме этой страницы, не хранится
  const known = exchanges.map(({answer}) => answer?.known).filter(Boolean).at(-1);

  // Подсказки из последнего ответа, где они есть: после «спасибо» остаются прежние
  const suggestions = exchanges.map(({answer}) => answer?.suggestions).filter(Boolean).at(-1);

  // Ответ длиннее экрана, поэтому держим вопрос сверху, а не проматываем чат в самый низ
  useEffect(() => {
    lastQuestion.current?.scrollIntoView({block: 'start'});
  }, [exchanges]);

  async function send(text: string, previous?: Answer['known']) {
    const question = text.trim();
    if (!question) return;

    const id = nextId.current++;
    setExchanges(list => [...list, {id, question}]);
    const answer = await ask(question, previous);
    setExchanges(list => list.map(item => (item.id === id ? {...item, answer} : item)));
  }

  return (
    <div className="page">
      <main className="messages">
        {isEmpty ? (
          <EmptyState
            headingLevel={1}
            title="Когда паспорт с визой будет готов?"
            description="Считаю по свежим отчётам людей, сколько ждут визу после подачи в Италию, Францию и Испанию."
            actions={
              <VStack gap={2}>
                {EXAMPLES.map(({question}) => (
                  <ClickableCard key={question} label={question} padding={2} onClick={() => send(question)}>
                    <Text>{question}</Text>
                  </ClickableCard>
                ))}
              </VStack>
            }
          />
        ) : (
          <ChatMessageList className="column" align="top" gap={6}>
            {exchanges.flatMap(({id, question, answer}, i) => [
              <ChatMessage
                key={`${id}-question`}
                ref={i === exchanges.length - 1 ? lastQuestion : undefined}
                className="question"
                sender="user">
                <ChatMessageBubble>{question}</ChatMessageBubble>
              </ChatMessage>,
              <ChatMessage key={`${id}-answer`} sender="assistant">
                <ChatMessageBubble variant="ghost" width="100%">
                  {answer ? <AnswerView answer={answer} /> : <Text color="secondary">Ищу отчёты…</Text>}
                </ChatMessageBubble>
              </ChatMessage>,
            ])}
          </ChatMessageList>
        )}
      </main>

      <footer className="column composer">
        {!isEmpty && (
          // Подсказка продолжает разговор, а пример — новый вопрос: прошлые страна и дата к нему не добавляются.
          // «Новый разговор» стоит здесь, а не в поле ввода: поле заблокировано, пока чат ждёт ответ
          <div className="examples" role="group" aria-label="Новый разговор и подсказки">
            <Button label="Новый разговор" size="sm" variant="ghost" onClick={() => setExchanges([])} />
            {suggestions
              ? suggestions.map(text => (
                  <Button key={text} label={text} size="sm" isDisabled={isWaiting} onClick={() => send(text, known)} />
                ))
              : EXAMPLES.map(({label, question}) => (
                  <Button key={label} label={label} size="sm" isDisabled={isWaiting} onClick={() => send(question)} />
                ))}
          </div>
        )}
        <ChatComposer
          placeholder={known ? 'Уточните страну, город или дату' : 'Спросите про срок визы'}
          isDisabled={isWaiting}
          onSubmit={text => send(text, known)}
        />
      </footer>
    </div>
  );
}
