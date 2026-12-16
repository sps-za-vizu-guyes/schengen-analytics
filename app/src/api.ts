import {EXAMPLES, UNKNOWN_QUESTION} from './mocks';
import type {Answer} from './types';

const MOCK_DELAY_MS = 600;

/** Единственное место, где интерфейс обращается за ответом. Бэкенд подключается здесь. */
export async function ask(question: string): Promise<Answer> {
  await new Promise(resolve => setTimeout(resolve, MOCK_DELAY_MS));
  return EXAMPLES.find(example => example.question === question)?.answer ?? UNKNOWN_QUESTION;
}
