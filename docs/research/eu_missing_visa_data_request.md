# Запрос недостающей визовой статистики по гражданам РФ

Чтобы закрыть пробелы в рядах, нужна таблица с одновременным разрезом по
гражданству, категории визы, календарному году и показателю. Общие итоги
по консульствам в России и отдельные таблицы национальностей эту задачу не решают.

Приоритетные адресаты: статистическое или консульское подразделение MAECI Италии,
МИД Греции, а для Венгрии — KKM и профильное статистическое подразделение OIF.
Проверенные источники и распределение данных между ведомствами описаны в
[исследовании Италии](<eu_expansion_italy.md>),
[Греции](<eu_expansion_greece.md>) и
[Венгрии](<eu_expansion_hungary.md>).

## Спецификация таблицы

| Поле | Запрашиваемое содержание |
| --- | --- |
| Годы | Каждый полный календарный год с 2009 по 2025; частичные периоды отдельно с точными датами |
| Гражданство | Гражданство РФ, как оно записано в визовой системе; не место проживания или подачи |
| Категории | Uniform short-stay C и LTV отдельно; A и национальные D отдельно, без смешения с C |
| Показатели | Поданные заявления, фактически выданные визы, отказы; положительные решения отдельно, если они отличаются от выдач |
| Охват | Все места подачи, включая третьи страны; консульские и пограничные органы отдельно |
| Представительство | Обработка за другие государства и обработка другими государствами за эту страну, с объяснением включения в итоги |
| Определения | Календарные потоки или когорта заявлений; учёт отозванных заявлений, аннулированных и отменённых виз; изменения классификации |
| Формат | CSV/XLSX или опубликованные таблицы с URL, названием листа/таблицы, датой редакции и методологией |
| Пропуски | Отдельно отсутствующие, не собираемые и не раскрываемые значения; не заменять нулём |

## Текст на английском языке

Subject: Aggregate short-stay visa statistics for Russian citizens, 2009–2025

Dear Consular or Statistics Department,

Please provide any existing published or releasable aggregate tables for each
calendar year from 2009 to 2025 showing applications lodged, visas issued and
visa refusals for applicants whose recorded citizenship is Russian Federation.

Please distinguish uniform short-stay C visas and limited territorial validity
visas. Airport-transit A and national long-stay D visas should remain separate.
For years preceding Schengen participation, please label national short-stay
visas separately.

The requested citizenship breakdown should cover applications worldwide,
including Russian citizens applying in third countries. Please identify the
coverage of consular posts, border authorities and representation arrangements.
Please also state whether these are calendar-year flows or outcomes for a
cohort of applications and whether positive decisions differ from actual visa
issuance.

CSV or XLSX, or links to existing official tables and methodology, would be
appreciated. If a requested breakdown is unavailable, please identify the
missing years and measures rather than substituting country-of-application
statistics or zero values. No individual or personally identifiable records
are requested.

Thank you.
