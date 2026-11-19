# Локальный аудит источников: группа B

Проверены все 32 назначенные записи inventory: FR, LT, NO, CH, DK, EE, FI, LU, NL, включая ручные файлы и aliases. Проверка без сети; исходники не изменены. Номера PDF далее физические, печатный номер указан отдельно. Числа — опубликованные события, не уникальные люди. Машиночитаемый результат: `/private/tmp/eu_audit_group_b.json`.

## Существенные результаты

| Страна | Подтвержденные данные РФ | Граница применимости |
|---|---|---|
| FR | Short-stay выдачи 2025: **169 061**, диаграмма 6% округлена | Court séjour в национальном определении, включая заморские исключения. Остальной nationality ряд — все типы |
| LT | Schengen выдачи 2023: **2 195**; 2024: **2 034**; 2025: **1 727** | Источник пишет Schengen, не выделяя C/A. РФ заявлений, отказов, MEV нет |
| NO | 2009: **41 195** положительных, **341** отказ, **41 536** обработано; MEV **12 260** в нарративе. Grants 2023: **1 572**, 2024: **1 701**, 2025: **1 457** | Первая инстанция. 2009 обработано ≠ число подач. Проценты 79/84/81 округлены |
| CH | Schengen apps/refusals: 2021 **6 515/30**, 2022 **11 690/1 199**; выдачи 2022 **10 491**, VrG/LTV **155** | Заявления A+C; выдачи Schengen с LTV. Все типы 15 234/14 032 не заменяют эти показатели |
| DK | Grants 2018 **8 683**, 2019 **7 832**, цели 2019 | Включены решения за представляемые страны, исключены решения других стран за Данию. В отчете 2025 РФ вне top10 |
| FI | Около **3 800** заявлений 2025 | Приблизительный нарратив; нет RF выдач/отказов/MEV |
| EE | Количества РФ не найдено | В top5 только названия. **8 911** — общее число C, не РФ |
| LU | Подписано «russe, **1 517**» | Диаграмма «Visas par nationalité» не фиксирует C/D и заявления/выдачи: только context |
| NL | 24.02–07.10.2022: total **2 460**, Россия **1 917**, за Россией **534** | Частичный год; компоненты дают **2 451**, расхождение 9 сохранено |

## Франция: реальные файлы и версии

[Отчет 2025](https://www.immigration.interieur.gouv.fr/sites/dgef/files/medias/documents/2026-06/EM%202026%20-145%20La%20d%C3%A9livrance%20de%20visas%20aux%20%C3%A9trangers%20en%202025.pdf): p3, Figure4 и последнее предложение правой колонки прямо дают 169061 short-stay выдачу гражданам РФ; p9 Encadré1 определяет short-stay и исключения для overseas. p7 Figure10 содержит все типы, а не C. FR-01 и MANUAL-FR-2025-report — один физический файл, observations не дублируются.

[Таблицы, публикация 2026](https://www.immigration.interieur.gouv.fr/sites/dgef/files/medias/documents/2026-06/La%20d%C3%A9livrance%20de%20visas%20aux%20%C3%A9trangers%20au%2030%20juin%202026.xlsx): лист `Nationalités`, годы в B5:AF5; строки RUSSE: B8=312375 (2014), E9=181621 (2015), H10=174116 (2016), K9=263018 (2017), N7=373051 (2018), Q7=487123 (2019), T7=78827 (2020), W20=12504 (2021), Z13=68746 (2022), AC11=116401 (2023), AF12=141448 (2024); B26=2025, A32=RUSSE/B32=172927. Это **all types**. Лист CS имеет все гражданства (`A20`), поэтому его нельзя соединять с RUSSE как совместную таблицу.

[Предварительные таблицы 2024](https://www.immigration.interieur.gouv.fr/sites/dgef/files/2025-04/20250204-chiffres-la-delivrance-de-visas-aux-%C3%A9trangers-donnees.xlsx): `Nationalités!AF12=141458`, заголовок AF5=2024(p). [Отчет 2024](https://www.immigration.interieur.gouv.fr/sites/dgef/files/2025-04/20250204-chiffres-la-delivrance-de-visas-aux-etrangers.pdf), p5 table4.1 подтверждает 141458 и округленную долю long-stay3.6%. Новая версия меняет 2024 на141448; обе сохранены с флагом версии. Нельзя получать точный C из округленной LS-доли: транзит выделен отдельно. FR-02 — сохраненная страница Cloudflare HTTP403, не доступный архив.

## Литва

[Yearbook2023](https://migracija.lrv.lt/public/canonical/1724756643/856/yearbook2023.pdf), pp34–36 table6.7, Russia p35: Schengen2195, national446. [Yearbook2024](https://migracija.lrv.lt/public/canonical/1750415285/1331/MM%202024%20EN.pdf), pp37–39 table6.7, RussianFederation p38:2034/111. [Yearbook2025](https://migracija.lrv.lt/public/canonical/1775713190/1573/yearbook2025.pdf), pp25–26 table6.7:1727/66; LT-02 и MANUAL-LT-yearbook-2025 — один файл. Национальные D в наблюдения не включены.

В 2024 table6.4 p36 указывает Schengen28410/D2251; table6.7 p39 —28814/2206. Российская строка визуально читается2034/111, внутреннее расхождение не исправлено. Таблицы заявлений по гражданству относятся к D; FTD/FRTD и отказы во въезде не являются C.

[Yearbook2015](https://migracija.lrv.lt/public/canonical/1726047556/876/yearbook2015.pdf): p42 tables5.1.1–5.1.2 дают общие выдачи C2011–2015 и решения по месту, без РФ-гражданства; p48 table5.3.5 подтверждает представительство Эстонией в Пскове; p54 table6.1 касается FTD/FRTD. LT-01 — HTTP403. Год в метаданных новых PDF устаревший: использован год титула/тела.

## Норвегия

[NO-04](https://www.udi.no/globalassets/global/aarsrapporter_i/aarsrapport-2009.pdf), p67/printed66 table6: Russland41195/341/41536 (Innvilgelse/Avslag/Totalt). Соседняя table7 по постам — география. p36/printed35 содержит нарративные applications 41 100 и MEV 12 260 за 2009. Источник не указывает округление; точность отдельно не документирована. Не заменять ими таблицу обработанных решений. Приведенные в тексте2008 значения вне периода задачи.

[NO-01](https://www.udi.no/en/statistics-and-analysis/statistics/besoksvisum-innvilget-i-forste-instans-etter-statsborgerskap-2025/), HTML table1, `Statsborgerskap`, row `Russland`:1457 и81%. [2024](https://www.udi.no/statistikk-og-analyse/statistikk/besoksvisum-innvilget-i-forste-instans-etter-statsborgerskap-2024/):1701/84%; [2023](https://www.udi.no/statistikk-og-analyse/statistikk/besoksvisum-innvilget-i-forste-instans-etter-statsborgerskap-2023/):1572/79%. Все — первая инстанция; отказов из процентов не вычислял.

[NO-02](https://www.udi.no/en/statistics-and-analysis/statistics/innvilgede-besoksvisum-etter-statsborgerskap-og-maned-2025/), caption `Januar-desember2025`, row `Russland`: Jan–Dec80,125,137,155,182,122,134,131,95,132,70,94; опубликованный Totalt1457. Месяцы отдельно от annual; флаг `overlaps_annual_series`. [NO-03](https://www.udi.no/statistikk-og-analyse/statistikk/?filter=8&year=0) и [archive-page2](https://www.udi.no/statistikk-og-analyse/statistikk/?year=0&filter=8&page=2) — каталоги; в page2 есть ссылки2019–2022, без встроенных национальных чисел.

## Швейцария

[CH-02](https://www.sem.admin.ch/dam/sem/de/data/publiservice/statistik/visamonitoring/ab-2020/visamonitoring-2022.pdf.download.pdf/visamonitoring-2022-d.pdf), p17 table1.7 rowRussland:2022 Schengen11690/1199/10.3%; comparative2021=6515/30/0.5%. p15 table1.5 разделяет A+C applications11690 и D3544; общий15234 не C. Issued14032 — все типы, VrG155 — отдельное территориальное подмножество. p24 footnote3 утверждает, что purpose charts относятся к **выданным Schengen**; p25 chart4.3 прямо подписан Russland10491. Цели:tourism2441, business1907, family/friends5085, school82, official404, medical339, other233. Это подмножества10491, не дополнительные выдачи. p13: A показывается только в общем total, поэтому A/C не разделял.

p8 footnote1: Швейцария включает обработку за другие Schengen states; заявления, обработанные другими государствами за Швейцарию, входят в статистику этих государств. p16 график месячных all-type заявлений2020–2022 не имеет подписанных чисел: значения по высоте столбцов не восстанавливались. [CH-01](https://www.sem.admin.ch/sem/de/home/publiservice/statistik/visamonitoring.html) явно сообщает прекращение Visa Monitoring в2023; ежегодные ссылки2015–2022, не полный2009–2025 ряд.

## Дания

[DK-02](https://us.dk/media/ypanbpcu/talogfakta2019_web-final-a.pdf), p50/printed48 определяет short-stay до90days с uniform и DK-limited validity. p51/printed49 `Visumtilladelser`, rowRusland:2018=8683,2019=7832; цели2019 tourist3607/business1771/visit1583/culture-sport639/official40/study38. Grant не подменен физической выдачей. Footnote по authority totals включает представляемые другие страны и исключает обработку другими государствами за DK. p52 Moskva — география.

[DK-03](https://us.dk/media/daalqr13/tal-og-fakta-2025-rev-09062026-a.pdf), pp62–64 G.1/G.2/G.4: РФ не опубликована среди top nationalities2025; число вØvrige нельзя считать РФ. Есть общенациональные визовые данные2021–2025 и многочисленные РФ asylum/residence таблицы другого предмета. [DK-01](https://us.dk/tal-og-statistik/tal-og-fakta/) — каталог и ссылка на документацию, без RFvalues.

## Финляндия, Эстония, Люксембург, Нидерланды

[FI-01](https://emn.fi/wp-content/uploads/EMN_Asylum-and-Migration-Overview_Finland-2025.pdf), p55 section9.2: Russian nationals applications `around3800`2025. p54общие91068заявлений/78031выдач и p55border149 — все гражданства. УсловиеMEV вp55 — качественная политика, не RFcount.

[EE-01](https://www.emn.ee/statistics/luhiajalised-viisad-a-ja-c-top-5-kodakondsus/), main h1 `Lühiajalised viisad(A ja C)2025`, stat8911 и hidden top5 names: Venemaa без числа. [EE-04](https://www.emn.ee/wp-content/uploads/2026/05/Randestatistika-2026-EST_veeb.pdf), p4/printed6–7 визуально содержит Ctotals2021–2025 и только названия top5; отдельного РФ значения нет. [EE-02](https://www.emn.ee/en/migration-statistics-2021-2025-overview-now-published/) — narrative overview с Ctotal8911, [EE-03](https://www.emn.ee/en/publication/migration-statistics-2021-2025/) — страница публикации. RF738 наp15PDF — отказы во въезде, не визовые отказы.

[LU-02](https://mae.gouvernement.lu/dam-assets/minist%C3%A8re/rapports-annuels/rapport-annuel-2025.pdf), p28 верхняя диаграмма `Visas par nationalité`: russe1517 проверено визуально. p25 обсуждает и C и D; p27 nationalityapplications; категория/исход диаграммы не указаны. Сохранено только `context_only`. Moscow1192 p26 — пост, не citizenship; нижняя диаграммаp28 C50/D136 — выдача на территории Люксембурга всех гражданств, не тот же срез. [LU-01](https://mae.gouvernement.lu/fr/le-ministere/rapports-annuels.html) содержит ссылки ежегодников2009–2025, не сами РФ данные.

[NL-01](https://www.eerstekamer.nl/bijlage/20221101/verslag_van_de_raad_buitenlandse/document3/f=/vlxoi63gnxif.pdf), p6/printed5of7 answer4:24.02–07.10.2022 RU KVVtotal2460; Russia1917; nonRussia534; явное расхождение2460vs2451. РоссияMarch1147/April530; третьи страныUK106/UAE87/Ireland57 — подмножества, не дополнительные общенациональные числа. Для подачи в третьих странах требуется `bestendig verblijf`; источниковые значения не исправлены, не экстраполированы на год.
