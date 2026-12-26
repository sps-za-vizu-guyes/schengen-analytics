import type {Answer} from './types';

const FAILED: Answer = {
  text: 'Не получилось ответить, попробуйте ещё раз через минуту.',
};

/** Единственное место, где интерфейс обращается за ответом. known — что чат понял раньше в этом разговоре. */
export async function ask(question: string, known?: Answer['known']): Promise<Answer> {
  try {
    const response = await fetch('/api/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question, known}),
    });
    return response.ok ? await response.json() : FAILED;
  } catch {
    return FAILED;
  }
}
