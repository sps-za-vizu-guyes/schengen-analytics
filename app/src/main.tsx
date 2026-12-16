import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {InternationalizationProvider} from '@astryxdesign/core/i18n';
import ru from '@astryxdesign/core/locales/ru-RU.generated.js';
import {Theme} from '@astryxdesign/core/theme';
import {neutralTheme} from '@astryxdesign/theme-neutral/built';
import './index.css';
import {App} from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <InternationalizationProvider locale="ru-RU" messages={{'ru-RU': ru}}>
      <Theme theme={neutralTheme}>
        <App />
      </Theme>
    </InternationalizationProvider>
  </StrictMode>,
);
