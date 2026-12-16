// Ответы-заглушки для первого сценария («Сколько займёт виза»).
// Срок, разброс за год и число отчётов взяты из docs/product/data.md и scenarios.md.
// Строки отчётов выдуманы в пределах этих цифр.

import type {Answer, Example, Report} from './types';

const TERM_LABEL = 'От подачи до готового паспорта';

// Москва и регионы в Италии считаются вместе, поэтому отчёты у них одни
const ITALY_REPORTS: Report[] = [
  {city: 'Москва', submitted: '02.10', ready: '07.12', days: 66},
  {city: 'Казань', submitted: '28.09', ready: '01.12', days: 64},
  {city: 'Самара', submitted: '15.10', ready: '30.11', days: 46},
  {city: 'Москва', submitted: '24.08', ready: '20.11', days: 88},
  {city: 'Екатеринбург', submitted: '12.09', ready: '06.11', days: 55},
];

const ITALY_EVIDENCE = {reportCount: 27, reports: ITALY_REPORTS};

export const EXAMPLES: Example[] = [
  {
    label: 'Франция, Москва',
    question: 'Подаюсь во Францию в Москве. Когда паспорт будет на руках?',
    answer: {
      label: TERM_LABEL,
      headline: '17 дней',
      text: 'В 2026 году по месяцам было от 14 до 50. Сколько ждать слота, неизвестно; когда он пойман, до подачи обычно 8 дней.',
      dataDate: '15.12.2026',
      evidence: {
        reportCount: 28,
        reports: [
          {city: 'Москва', submitted: '24.11', ready: '11.12', days: 17},
          {city: 'Москва', submitted: '20.11', ready: '05.12', days: 15},
          {city: 'Москва', submitted: '10.11', ready: '28.11', days: 18},
          {city: 'Москва', submitted: '02.11', ready: '24.11', days: 22},
          {city: 'Москва', submitted: '23.10', ready: '06.11', days: 14},
        ],
      },
    },
  },
  {
    label: 'Италия к 10 марта',
    question: 'Еду в Италию 10 марта, подаюсь в Москве. Когда начинать?',
    answer: {
      label: 'Подать документы',
      headline: 'до 5 января',
      text: 'Это при обычном сроке, 64 дня. В самый долгий месяц года ждали 83, тогда до 17 декабря. Поиск слота сюда не входит.',
      dataDate: '15.12.2026',
      evidence: ITALY_EVIDENCE,
    },
  },
  {
    label: 'Италия, Казань',
    question: 'Италия, подаюсь в Казани. Сколько ждать?',
    answer: {
      label: TERM_LABEL,
      headline: '64 дня',
      text: 'Это срок по всем городам, кроме Петербурга: по самой Казани всего 38 отчётов за год. По месяцам было от 34 до 83. Сколько ждать слота, неизвестно; когда он пойман, до подачи обычно 4 дня.',
      dataDate: '15.12.2026',
      evidence: ITALY_EVIDENCE,
    },
  },
  {
    label: 'Италия, Петербург',
    question: 'Италия, подаюсь в Петербурге. Сколько ждать?',
    answer: {
      label: TERM_LABEL,
      headline: '10 дней',
      text: 'Отчётов мало, цифра приблизительная. В 2026 году по месяцам было от 9 до 20. Сколько ждать слота, неизвестно; когда он пойман, до подачи обычно 4 дня.',
      dataDate: '15.12.2026',
      evidence: {
        reportCount: 6,
        reports: [
          {city: 'Петербург', submitted: '27.11', ready: '07.12', days: 10},
          {city: 'Петербург', submitted: '18.11', ready: '27.11', days: 9},
          {city: 'Петербург', submitted: '10.11', ready: '20.11', days: 10},
          {city: 'Петербург', submitted: '02.11', ready: '18.11', days: 16},
          {city: 'Петербург', submitted: '26.10', ready: '06.11', days: 11},
          {city: 'Петербург', submitted: '19.10', ready: '27.10', days: 8},
        ],
      },
    },
  },
  {
    label: 'Слот на Испанию',
    question: 'Сколько ловить слот на Испанию в Москве?',
    answer: {
      label: 'Ожидание слота',
      headline: 'Неизвестно',
      text: 'Сколько дней люди ловят слот, в наших данных не видно. Когда он пойман, до подачи в Испании обычно 3 дня, а в худший день из десяти — 9.',
      dataDate: '26.11.2026',
    },
  },
  {
    label: 'Греция',
    question: 'А сколько ждать Грецию?',
    answer: {
      label: TERM_LABEL,
      headline: 'Нет данных',
      text: 'Свежих отчётов по Греции у нас нет. Сейчас отвечаем про Италию, Францию и Испанию.',
    },
  },
];

export const UNKNOWN_QUESTION: Answer = {
  text: 'Прототип пока понимает только примеры. Выберите вопрос над полем ввода.',
};
