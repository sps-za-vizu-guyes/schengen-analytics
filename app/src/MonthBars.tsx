import {Text} from '@astryxdesign/core/Text';

const MAX_BAR_HEIGHT = 64;

/** Столбики срока по месяцам. Сейчас на экране не показываются, оставлены для дашборда. */
export function MonthBars({months}: {months: {name: string; days: number}[]}) {
  const longest = Math.max(...months.map(month => month.days));

  return (
    <ul className="months" aria-label="Срок по месяцам, дней">
      {months.map(({name, days}) => (
        <li key={name} className="month">
          <Text type="supporting" size="2xs" hasTabularNumbers>
            {days}
          </Text>
          <div className="month-bar" style={{height: (days / longest) * MAX_BAR_HEIGHT}} />
          <Text type="supporting" size="2xs" color="secondary">
            {name}
          </Text>
        </li>
      ))}
    </ul>
  );
}
