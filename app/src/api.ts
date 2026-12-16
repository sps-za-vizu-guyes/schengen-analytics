import type {Answer} from './types';

const FAILED: Answer = {
  text: 'Не получилось получить ответ. Попробуйте ещё раз через минуту.',
};

/** Единственное место, где интерфейс обращается за ответом. */
export async function ask(question: string): Promise<Answer> {
  try {
    const response = await fetch('/api/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question}),
    });
    return response.ok ? await response.json() : FAILED;
  } catch {
    return FAILED;
  }
}
