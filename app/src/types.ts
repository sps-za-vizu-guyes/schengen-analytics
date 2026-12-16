// Форма ответа, которую интерфейс ждёт от бэкенда. Всё приходит готовым:
// сроки, даты и формулировки фронтенд не считает и не придумывает.

export interface Report {
  city: string;
  submitted: string;
  ready: string;
  days: number;
}

export interface Answer {
  /** Что означает заголовок, например «От подачи до готового паспорта» */
  label?: string;
  /** Сам ответ, крупно: срок, дата или «Неизвестно» */
  headline?: string;
  /** Пояснение в одну-три фразы */
  text: string;
  /** На какую дату данные. Нет, если ответ не опирается на данные */
  dataDate?: string;
  /** На скольких отчётах стоит срок и часть из них. Нет, если срока в ответе нет */
  evidence?: {reportCount: number; reports: Report[]};
}

export interface Example {
  /** Короткая подпись кнопки над полем ввода */
  label: string;
  question: string;
  answer: Answer;
}
