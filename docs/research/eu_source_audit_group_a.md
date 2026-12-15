# Аудит источников: Польша, Словакия, Австрия, Чехия, Германия

Проверены все 31 записи назначенного инвентаря, включая одинаковые HTML-оболочки и уже рассмотренные файлы. Оригиналы и манифесты не изменялись, сеть не использовалась. PDF-страницы ниже — физические, с единицы. Числа обозначают визовые события, а не уникальных людей. JSON содержит 571 наблюдений; консульские строки и цели поездки имеют отдельные поля и не должны складываться с общими итогами.

## Польша

[PL-06](https://www.gov.pl/attachment/06c2ab9f-fec3-42eb-959b-2b5e08577fe5), с.1, строка ROSJA, таблица Wizy Schengen: **9177** положительных решений в 2021 и **2228** в 2022. Это полные годы и другая метрика, чем выдачи C в полугодовых XLSX. Размерность гражданства подтверждают также строки безгражданства и беженцев на с.2–3. Заголовок Schengen не раскрывает uniform/LTV и явно не обозначает A/C.

| Источник | Период | РФ, C | Метрика и точный локатор |
|---|---|---:|---|
| [PL-03](https://api.dane.gov.pl/media/resources/20250819/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2025.xlsx) | 2025 H1 | 98 | positive_decisions; `udzielenia_2025!C110`, гражданство `A110`, тип `C1` |
| [PL-04](https://api.dane.gov.pl/media/resources/20260127/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_II_p%C3%B3%C5%82roczu_2025.xlsx) | 2025 H2 | 97 | positive_decisions; `Arkusz1!C107`, гражданство `A107`, тип `C1` |
| [PL-citizenship-2021-H1](https://api.dane.gov.pl/media/resources/20211213/wizy_-_obywatelstwo_-_I_po%C5%82owa_2021.xlsx) | 2021 H1 | 3683 | visas_issued; `wizy - obywatelstwo!C103`, гражданство `A103`, тип `C4` |
| [PL-citizenship-2023-H1](https://api.dane.gov.pl/media/resources/20230901/udzielone_wizy_obywatelstwa_-_I_p%C3%B3%C5%82rocze_2023.xlsx) | 2023 H1 | 251 | visas_issued; `Arkusz1!C112`, гражданство `A112`, тип `C4` |
| [PL-citizenship-2024-H1](https://api.dane.gov.pl/media/resources/20241231/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2024.xlsx) | 2024 H1 | 156 | positive_decisions; `Arkusz1!C108`, гражданство `A108`, тип `C2` |
| [PL-citizenship-2024-H2](https://api.dane.gov.pl/media/resources/20250319/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_II_p%C3%B3%C5%82roczu_2024.xlsx) | 2024 H2 | 188 | positive_decisions; `pozytywne decyzje wizowe_ta (2!C108`, гражданство `A108`, тип `C1` |

У [PL-03](https://api.dane.gov.pl/media/resources/20250819/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2025.xlsx) период и positive decisions подтверждены также [PL-07](<../../data/eu_data/PL/PL-07.json>), `data[38].attributes.title/notes`; лист сам содержит `udzielenie`. У [PL-citizenship-2024-H1](https://api.dane.gov.pl/media/resources/20241231/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2024.xlsx) заголовок говорит «положительные визы», каталог — «положительные решения». У [PL-citizenship-2024-H2](https://api.dane.gov.pl/media/resources/20250319/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_II_p%C3%B3%C5%82roczu_2024.xlsx) `A1` явно задаёт положительные решения за 01.07–31.12.2024; противоположный API title про заявления по учреждениям ошибочен относительно содержимого. Полугодия здесь не агрегированы.

[PL-05](https://api.dane.gov.pl/media/resources/20260731/Lista_udzielonych_pozytywnych_decyzji_wizowych_i_z%C5%82o%C5%BConych_wniosk%C3%B3w_w_kat._A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2026.xlsx) исключён из наблюдений: первый лист — H1 2026 по гражданству, второй — заявления по городам/консульствам. [PL-01](https://dane.gov.pl/pl/institution/33%2Cministerstwo-spraw-zagranicznych) и [PL-02](https://dane.gov.pl/pl/dataset/24805%2Clista-udzielonych-pozytywnych-decyzji-wizowych-c-d) — одинаковые оболочки JavaScript, без строк данных. JSON ресурсов — ссылки на XLSX, а не показатели.

## Словакия

| Источник | Полный год | Заявления C | Выдачи C | Точный локатор РФ |
|---|---:|---:|---|
| [SK-04](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2022/2022-rocenka-UHCP-SK.pdf) | 2022 | 1442 | 1378 | с.20, раздел 1.3 Víza, строка Rusko, отдельные C-колонки |
| [SK-04](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2022/2022-rocenka-UHCP-SK.pdf) | 2021 | 1106 | 1081 | с.21, раздел 1.3 Víza, строка Rusko, отдельные C-колонки |
| [SK-05](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2013/2013-rocenka-UHCP-SK.pdf) | 2013 | 28039 | 27876 | с.15, раздел 1.3 Víza, строка Rusko, отдельные C-колонки |
| [SK-05](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2013/2013-rocenka-UHCP-SK.pdf) | 2012 | 17927 | 17859 | с.16, раздел 1.3 Víza, строка Rusko, отдельные C-колонки |
| [SK-yearbook-2021](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2021/2021-rocenka-UHCP-SK.pdf) | 2021 | 1106 | 1081 | с.20, раздел 1.3 Víza, строка Rusko, отдельные C-колонки |
| [SK-yearbook-2021](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2021/2021-rocenka-UHCP-SK.pdf) | 2020 | 1972 | 1957 | с.21, раздел 1.3 Víza, строка Rusko, отдельные C-колонки |
| [SK-02](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2025/2025-rocenka-UHCP-SK.xlsx) | 2024 | 567 | 513 | `LM_3_VIZA!A14,C14,F14`; заголовки строк 1–4 |
| [SK-02](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2025/2025-rocenka-UHCP-SK.xlsx) | 2025 | 1815 | 1731 | `LM_3_VIZA!I10,K10,N10`; заголовки строк 1–4 |
| [SK-03](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2024/2024-rocenka-UHCP-SK.xlsx) | 2023 | 697 | 666 | `LM_3_VIZA!A8,C8,F8`; заголовки строк 1–4 |
| [SK-03](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2024/2024-rocenka-UHCP-SK.xlsx) | 2024 | 567 | 513 | `LM_3_VIZA!I14,K14,N14`; заголовки строк 1–4 |
| [SK-yearbook-2023](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2023/2023-rocenka-UHCP.xlsx) | 2022 | 1442 | 1378 | `LM_3_VIZA!A5,C5,F5`; заголовки строк 1–4 |
| [SK-yearbook-2023](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2023/2023-rocenka-UHCP.xlsx) | 2023 | 697 | 666 | `LM_3_VIZA!I8,K8,N8`; заголовки строк 1–4 |

Определения различаются: [SK-05](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2013/2013-rocenka-UHCP-SK.pdf), с.6, определяет C как краткосрочную визу; [SK-04](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2022/2022-rocenka-UHCP-SK.pdf), с.5, и [SK-yearbook-2021](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2021/2021-rocenka-UHCP-SK.pdf), с.5, включают uniform и LTV без разделения. Современные XLSX ([SK-02](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2025/2025-rocenka-UHCP-SK.xlsx), [SK-03](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2024/2024-rocenka-UHCP-SK.xlsx), [SK-yearbook-2023](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2023/2023-rocenka-UHCP.xlsx)), `POJMY!A24`, называют C «jednotné vízum». Эти определения сохранены раздельно, даже когда числа совпадают.

Перекрывающиеся редакции не заменены молча: C за 2021/2022/2023/2024 совпадают в перечисленных источниках, но D и общие итоги могут ревизоваться. В [SK-02](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2025/2025-rocenka-UHCP-SK.xlsx) `LM_3_VIZA!I115` повторяет label Rusko с D=1, C="-"; не прибавлено к основной строке `I10`, dash не превращён в ноль. Отрицательные SIS-заключения ([SK-05](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2013/2013-rocenka-UHCP-SK.pdf), с.18; [SK-04](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2022/2022-rocenka-UHCP-SK.pdf), с.24; XLSX `LM_3.4_VIZA_NESUHLASNE`) — не визовые отказы. Отказы не рассчитаны как заявления минус выдачи.

## Австрия

[AT-01](https://www.parlament.gv.at/gegenstand/XXVII/AB/17587) — карточка; фактическая таблица находится в [AT-02](https://www.parlament.gv.at/dokument/XXVII/AB/17587/imfname_1629421.pdf), с.6–8, «Anhang – Übersicht Visa C». С.1 и с.3 задают гражданство РФ; каждая строка — отдельное представительство. Извлечены все **52 поста × 3 периода × 3 метрики = 468 наблюдений** со странами подачи и названиями консульств. Периоды: 24.02–31.12.2022, 01.01–31.12.2023 и 01.01–20.03.2024. Национальный итог не напечатан и не рассчитан.

Для Москвы, с.7: заявления/выдачи/отказы — 6417/4207/1995; 5730/4165/1602; 1175/940/249 соответственно. Это контроль одной строки, не замена общим выдачам Австрии. На с.3–4 объяснено несовпадение заявлений и решений: недопустимые и возвращённые заявления, незавершённые дела и решения по более ранним обращениям. National D на с.4 исключены.

## Чехия

[CZ-02](https://mzv.gov.cz/file/5709701/_106_Statistika_viz___priloha.pdf), с.1, вопрос1: гражданам РФ выдано **47005, 1254, 630, 262, 124** Schengen-виз за 2020–2024. Ограничение прямо в первом предложении: **представительства Чехии в Российской Федерации**. В JSON сохранены `application_country=RU` и ограниченный охват. На той же странице вопрос2 содержит 13 целей поездки; 65 значений сохранены отдельно с флагом подкатегории и не сложены с итогами.

[CZ-01](https://mzv.gov.cz/jnp/cz/zahranicni_vztahy/vyrocni_zpravy_a_dokumenty/poskytnute_informace/statistika_viz_pro_ruske_obcany.html) объясняет пятилетний срок хранения/GDPR, но обещанные там 2019–2024 не равны фактически напечатанным 2020–2024. 2019 не превращён в ноль. Долгосрочные разрешения вопроса3 и с.2 исключены; отказ предоставить старую информацию не является визовым отказом.

## Германия

[DE-02](https://dserver.bundestag.de/btd/21/004/2100415.pdf), с.8, вопрос8, «zehn häufigste Staatsangehörigkeiten», строка Russisch: **670** исключительных виз на границе за 2024. Это отдельное `border_only` наблюдение; uniform/LTV в этой строке не разделены.

На той же с.8 число LTV **3290** относится к Российской Федерации как **стране выдачи**: вопрос10 прямо требует «Ausstellungsländer». Аналогично MEV-подобные таблицы `Land/Gebiet` на с.18–20 не подтверждают гражданство; они не извлечены как российские граждане. С.3–4 указывают закрытые подробные данные по странам/постам. [DE-01](https://www.auswaertiges-amt.de/de/service/visa-und-aufenthalt/2231558-2231558) — архив и мировые итоги без строки гражданства РФ.

[DE-03](https://dserver.bundestag.de/btd/21/086/2108653.pdf), физическая с.39 (печатная33), вопрос46 — national D посольства в Москве за 2022–2026, не C. С.40 — политический контекст без количественного ряда Schengen. D и 2026 исключены.

## Все записи инвентаря

| Источник | Результат анализа | Проверенные годы целевых таблиц |
|---|---|---|
| [PL-01](https://dane.gov.pl/pl/institution/33%2Cministerstwo-spraw-zagranicznych) | `app_shell_only` | — |
| [PL-02](https://dane.gov.pl/pl/dataset/24805%2Clista-udzielonych-pozytywnych-decyzji-wizowych-c-d) | `app_shell_only` | — |
| [PL-03](https://api.dane.gov.pl/media/resources/20250819/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2025.xlsx) | `partial_citizenship_data` | 2025 |
| [PL-04](https://api.dane.gov.pl/media/resources/20260127/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_II_p%C3%B3%C5%82roczu_2025.xlsx) | `partial_citizenship_data` | 2025 |
| [PL-05](https://api.dane.gov.pl/media/resources/20260731/Lista_udzielonych_pozytywnych_decyzji_wizowych_i_z%C5%82o%C5%BConych_wniosk%C3%B3w_w_kat._A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2026.xlsx) | `wrong_metric_scope` | — |
| [PL-06](https://www.gov.pl/attachment/06c2ab9f-fec3-42eb-959b-2b5e08577fe5) | `usable_citizenship_data` | 2021, 2022 |
| [PL-07](<../../data/eu_data/PL/PL-07.json>) | `catalog_only` | — |
| [SK-01](https://www.minv.sk/?rok-2025-2) | `catalog_only` | — |
| [SK-02](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2025/2025-rocenka-UHCP-SK.xlsx) | `usable_citizenship_data` | 2024, 2025 |
| [SK-03](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2024/2024-rocenka-UHCP-SK.xlsx) | `usable_citizenship_data` | 2023, 2024 |
| [SK-04](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2022/2022-rocenka-UHCP-SK.pdf) | `usable_citizenship_data` | 2022, 2021 |
| [SK-05](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2013/2013-rocenka-UHCP-SK.pdf) | `usable_citizenship_data` | 2013, 2012 |
| [AT-01](https://www.parlament.gv.at/gegenstand/XXVII/AB/17587) | `catalog_only` | — |
| [AT-02](https://www.parlament.gv.at/dokument/XXVII/AB/17587/imfname_1629421.pdf) | `partial_citizenship_data` | 2022, 2023, 2024 |
| [DE-01](https://www.auswaertiges-amt.de/de/service/visa-und-aufenthalt/2231558-2231558) | `catalog_only` | — |
| [DE-02](https://dserver.bundestag.de/btd/21/004/2100415.pdf) | `partial_citizenship_data` | 2024 |
| [DE-03](https://dserver.bundestag.de/btd/21/086/2108653.pdf) | `wrong_metric_scope` | — |
| [CZ-01](https://mzv.gov.cz/jnp/cz/zahranicni_vztahy/vyrocni_zpravy_a_dokumenty/poskytnute_informace/statistika_viz_pro_ruske_obcany.html) | `context_only` | — |
| [CZ-02](https://mzv.gov.cz/file/5709701/_106_Statistika_viz___priloha.pdf) | `partial_citizenship_data` | 2020, 2021, 2022, 2023, 2024 |
| [PL-resources-2021-H1](<../../data/eu_data/PL/additional/PL-resources-2021-H1.json>) | `catalog_only` | — |
| [PL-resources-2023-H1](<../../data/eu_data/PL/additional/PL-resources-2023-H1.json>) | `catalog_only` | — |
| [PL-resources-2024-H1](<../../data/eu_data/PL/additional/PL-resources-2024-H1.json>) | `catalog_only` | — |
| [PL-resources-2024-H2](<../../data/eu_data/PL/additional/PL-resources-2024-H2.json>) | `catalog_only` | — |
| [SK-catalog-2023](https://www.minv.sk/?rok-2023-2) | `catalog_only` | — |
| [SK-catalog-2021](https://www.minv.sk/?rok-2021-1) | `catalog_only` | — |
| [PL-citizenship-2021-H1](https://api.dane.gov.pl/media/resources/20211213/wizy_-_obywatelstwo_-_I_po%C5%82owa_2021.xlsx) | `partial_citizenship_data` | 2021 |
| [PL-citizenship-2023-H1](https://api.dane.gov.pl/media/resources/20230901/udzielone_wizy_obywatelstwa_-_I_p%C3%B3%C5%82rocze_2023.xlsx) | `partial_citizenship_data` | 2023 |
| [PL-citizenship-2024-H1](https://api.dane.gov.pl/media/resources/20241231/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_I_p%C3%B3%C5%82roczu_2024.xlsx) | `partial_citizenship_data` | 2024 |
| [PL-citizenship-2024-H2](https://api.dane.gov.pl/media/resources/20250319/Lista_udzielonych_pozytywnych_decyzji_wizowych_A_C_D_z_podzia%C5%82em_na_obywatelstwa_w_II_p%C3%B3%C5%82roczu_2024.xlsx) | `partial_citizenship_data` | 2024 |
| [SK-yearbook-2023](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2023/2023-rocenka-UHCP.xlsx) | `usable_citizenship_data` | 2022, 2023 |
| [SK-yearbook-2021](https://www.minv.sk/swift_data/source/policia/hranicna_a_cudzinecka_policia/rocenky/rok_2021/2021-rocenka-UHCP-SK.pdf) | `usable_citizenship_data` | 2021, 2020 |

Ни отсутствие строки, ни пустая ячейка, ни dash не записаны как нулевой визовый показатель. Явные нули исходных таблиц сохранены. Каталоги не создают наблюдений. Повторные версии имеют флаги перекрытия; одинаковые HTML-оболочки PL-01/PL-02 имеют общий канонический ID PL-01.
