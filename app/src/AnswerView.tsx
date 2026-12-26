import {useEffect, useRef, useState} from 'react';
import {Collapsible} from '@astryxdesign/core/Collapsible';
import {Table, proportional} from '@astryxdesign/core/Table';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import type {Answer} from './types';

const plural = new Intl.PluralRules('ru');

function reportsLabel(n: number) {
  const rule = plural.select(n);
  return `${n} ${rule === 'one' ? 'отчёт' : rule === 'few' ? 'отчёта' : 'отчётов'}`;
}

const COLUMNS = [
  {key: 'city', header: 'Город', width: proportional(2, {minWidth: 100})},
  {key: 'submitted', header: 'Подача', width: proportional(1.3, {minWidth: 56})},
  {key: 'ready', header: 'Готов', width: proportional(1, {minWidth: 56})},
  {key: 'days', header: 'Дней', width: proportional(1, {minWidth: 56}), align: 'end' as const},
];

/** Один шаблон на все ответы: что понял чат, сам ответ, пояснение, источник. */
export function AnswerView({answer}: {answer: Answer}) {
  const {label, headline, text, dataDate, evidence, understood} = answer;
  const [isOpen, setIsOpen] = useState(false);
  const reportsEnd = useRef<HTMLDivElement>(null);

  // Список раскрывается вниз, за поле ввода, поэтому подводим его на экран
  useEffect(() => {
    if (isOpen) reportsEnd.current?.scrollIntoView({block: 'nearest'});
  }, [isOpen]);

  return (
    <VStack gap={3}>
      {understood && (
        <Text type="supporting" color="secondary">
          Понял так: {understood}
        </Text>
      )}

      {headline && (
        <VStack gap={1}>
          {label && <Text color="secondary">{label}</Text>}
          <Text type="display-2" as="div">
            {headline}
          </Text>
        </VStack>
      )}

      {text.split('\n\n').map(paragraph => (
        <Text key={paragraph} as="p">
          {paragraph}
        </Text>
      ))}

      {evidence ? (
        <Collapsible
          isOpen={isOpen}
          onOpenChange={setIsOpen}
          trigger={
            <Text type="supporting" color="secondary">
              {reportsLabel(evidence.reportCount)} на {dataDate} · без доставки
            </Text>
          }>
          <VStack gap={2}>
            <Table
              className="reports"
              data={evidence.reports.map(report => ({...report}))}
              columns={COLUMNS}
              density="compact"
            />
            <Text type="supporting" color="secondary">
              Паспорта готовы за последние 60 дней. Показано отчётов: {evidence.reports.length} из{' '}
              {evidence.reportCount}.
            </Text>
            <div ref={reportsEnd} />
          </VStack>
        </Collapsible>
      ) : (
        dataDate && (
          <Text type="supporting" color="secondary">
            Данные на {dataDate}
          </Text>
        )
      )}
    </VStack>
  );
}
