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

  // Ответ длиннее экрана, поэтому держим вопрос сверху, а не проматываем чат в самый низ
  useEffect(() => {
    lastQuestion.current?.scrollIntoView({block: 'start'});
  }, [exchanges]);

  async function send(text: string) {
    const question = text.trim();
    if (!question) return;

    const id = nextId.current++;
    setExchanges(list => [...list, {id, question}]);
    const answer = await ask(question);
    setExchanges(list => list.map(item => (item.id === id ? {...item, answer} : item)));
  }

  return (
    <div className="page">
      <main className="messages">
        {isEmpty ? (
          <EmptyState
            headingLevel={1}
            title="Когда паспорт с визой будет готов?"
            description="Считаем по свежим отчётам людей, сколько ждут визу после подачи в Италию, Францию и Испанию."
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
          <div className="examples" role="group" aria-label="Примеры вопросов">
            {EXAMPLES.map(({label, question}) => (
              <Button key={label} label={label} size="sm" onClick={() => send(question)} />
            ))}
          </div>
        )}
        <ChatComposer placeholder="Спросите про срок визы" onSubmit={send} />
      </footer>
    </div>
  );
}
