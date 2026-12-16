import {Badge} from '@astryxdesign/core/Badge';
import {Heading} from '@astryxdesign/core/Heading';

/** Шапка страницы. Сейчас на экране не показывается, оставлена на будущее. */
export function Header() {
  return (
    <header className="header">
      <Heading level={1} type="display-3">
        Сколько займёт виза
      </Heading>
      <Badge variant="warning" label="Прототип, данные примерные" />
    </header>
  );
}
