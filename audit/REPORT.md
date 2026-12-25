# Audit der Backtests im Sim-Broker

Stand: 25.12.2026, Commit `1ccbafb`, Branch `audit-backtest`. Yahoo-Snapshot vom 25.12.2026, letzte Kerze 24.12.2026 14 Uhr.

Die sechs Fixes sind auf dem Branch umgesetzt, der nächste Abschnitt zeigt die Wirkung. Alles danach beschreibt den Stand vor den Fixes, Zeilennummern gelten für `1ccbafb`.

## Nach den Fixes

Alle Werte mit 2.000 €, ohne Hebel, 20 Monate, derselbe Snapshot. Die Spalten bauen aufeinander auf.

| | Vorher | Daten geprüft (Fix 2, 3, 5) | plus Kosten (Fix 6) | plus Aktien von damals (Fix 1) | Zufall 5 bis 95 % |
|---|---|---|---|---|---|
| **Firmenzahlen plus Momentum** | +71,3 % | +84,9 % | +83,9 % | **+62,2 %** | +8 bis +59 % |
| Lernend 5T/500T, Top 5 | +135,6 % | +101,1 % | +87,2 % | **+52,7 %** | −2 bis +73 % |
| Lernend 10T/500T, Top 3 | +164,0 % | +139,1 % | +126,5 % | **+65,3 %** | −8 bis +82 % |
| Lernend 5T/250T, Top 3 | +224,2 % | +146,3 % | +117,5 % | **+39,9 %** | −8 bis +82 % |
| Lernend 21T/750T, Top 5 | +121,1 % | +140,2 % | +127,3 % | **+101,2 %** | −2 bis +73 % |
| Lernend, ETFs | +26,0 % | +46,5 % | +46,5 % | **+46,5 %** | +20 bis +78 % |
| Lernend, ETFs und Rohstoffe | +3,6 % | +1,6 % | +1,6 % | **+1,6 %** | +7 bis +82 % |
| Schnitt der 6 Lernenden | +112,4 % | +95,8 % | +84,4 % | **+51,2 %** | |
| Günstig, profitabel und stabil | +63,3 % | +66,4 % | +66,1 % | **+32,1 %** | +8 bis +59 % |
| Median aller 94 Bots ohne Hebel | +26,0 % | +31,8 % | +29,0 % | **+26,5 %** | |
| Bots besser als der MSCI World | 32 von 94 | 34 | 32 | **23** | |
| MSCI World ETF | +41,2 % | +41,2 % | +41,2 % | **+41,2 %** | |

Über 23 Monate: „Firmenzahlen plus Momentum“ +54,0 % statt +64,0 %, Schnitt der Lernenden +40,5 % statt +96,9 %, MSCI World +24,8 %, Median aller Bots +19,0 % statt +24,5 %.

- **Der typische Bot schlägt den MSCI World nicht.** Von 94 Bots liegen über 20 Monate noch 23 vor ihm.
- **Über der Zufallsspanne** liegen von diesen Bots nur „Firmenzahlen plus Momentum“ (knapp) und „Lernend 21T/750T“. Beide sind im Nachhinein unter 94 herausgegriffen. Dass einige über der Spanne liegen, ist bei so vielen Bots auch ohne Können zu erwarten.
- **Die Zahlen bleiben wackelig.** Der richtige Kurs beim Buchwert hebt „Firmenzahlen plus Momentum“ allein um rund 15 Punkte, weil an wenigen Quartalsterminen andere Aktien gewählt werden. Bei den Lernenden verschieben schon kleine Korrekturen an selten gehandelten Werten einzelne Bots um 20 bis 40 Punkte.
- **Die Rückschläge der Lernenden** bleiben bei −37 bis −47 % (Aktien-Bots). Der MSCI World hatte −7,4 %.

### Was umgesetzt ist

| Fix | Wo | Was |
|---|---|---|
| 1 | `simbroker/members.py`, `Market.pool` | Eintritt und Austritt für Euro Stoxx 50, DAX und S&P 100. Außerhalb darf ein Bot eine Aktie erst ab dem 23.12.2026 kaufen. 19 frühere oder fehlende Mitglieder ergänzt, darunter Pernod Ricard, Kraft Heinz und Charter. |
| 2 | `Exchange.clear_gone`, `Service.revive`, `Market._liquid` | Nach 14 Tagen ohne Kurs wird zum letzten Kurs ausgebucht. Ob ein Wert genug gehandelt wird, entscheidet der Stand des jeweiligen Tages, nicht der von heute. |
| 3 | `market.daily_prices` | Tageskurse gegen Stundenkurse geprüft, Dividenden selbst herausgerechnet, Lücken überall gefüllt. Die Abspaltungen von Continental (17,59 €) und Thyssenkrupp (3,32 €) werden gutgeschrieben. |
| 4 | `simbroker/luck.py`, `Service.ranking`, `app.js` | Rangliste startet mit „Live“, daneben MSCI World und Zufallsspanne. |
| 5 | `strategies.figures` | Buchwert gegen den Kurs, wie er damals an der Börse stand. |
| 6 | `Exchange.half`, `Market.cap` | US-Aktien kosten die dreifache Spanne, bis New York um 9:30 Uhr Ortszeit öffnet. Ein Kauf ist auf 5 % des Tagesumsatzes begrenzt. |

### Geprüft

- **Zukunftstest A mit dem neuen Code:** 103 Bots, sechs Stichtage, gelöscht und verfälscht: 0 Abweichungen in allen zwölf Läufen.
- **Tests des Repos:** alle bestehenden bestanden, 17 neue dazu. Dafür liefert `tests/fake.py` jetzt Umsätze.
- **Indexlisten:** Der Euro Stoxx 50 vom September 2025, aus April 2023 und den Änderungen gerechnet, stimmt mit der veröffentlichten Liste in allen 50 Werten überein. Die S&P-100-Liste von Ende 2024, rückwärts aus September 2026 gerechnet, stimmt bis auf Intuitive Surgical mit der Liste aus dem ersten Audit überein.

### Was offen bleibt

- **15 frühere S&P-100-Werte fehlen weiter,** zum Beispiel AIG, Dow, MetLife und BlackRock. Yahoo hat für sie keine Euro-Kurse. Vier davon (AIG, Dow, MetLife, Simon Property) sind seitdem abgestiegen, das könnte also noch etwas schönen.
- **MDAX-Werte** zählen rückwirkend nicht, weil die früheren Mitglieder nicht vollständig belegt sind.
- **ETFs** haben keine Mitgliederliste. Themen-ETFs wie Halbleiter und Verteidigung stammen aus der Auswahl von 2026, der Bot „Lernend, ETFs“ hat diesen Vorteil also noch.
- **Geschätzt** sind der Faktor 3 vor New Yorker Börsenstart und die Grenze von 5 % des Umsatzes.
- **Der Beginn** von Wolters Kluwer im Euro Stoxx 50 (29.01.2024) ist aus dem Abschied von Flutter geschlossen. Er liegt vor dem Testzeitraum.
- **Nach dem Update** lädt der Server die Tageskurse neu und rechnet alles von vorn. Die bisherigen Live-Tage werden dabei ersetzt.
- Die Übersicht, der Reiter Ideen und Labs sortieren weiter nach der ganzen Zeit. Umgestellt ist nur die Rangliste.

## Fazit

1. Als Beleg für künftige Gewinne ist die Rendite nicht glaubwürdig: Die Handelslogik ist sauber und kennt keine künftigen Kurse, aber die Bots wählen aus einer Aktienliste, die erst im Dezember 2026 mit Wissen über die Gewinner entstanden ist.
2. Die +86,4 % gehören nicht zu „Momentum + Unternehmensbewertung“, sondern sind der Schnitt der sechs lernenden Bots; „Firmenzahlen plus Momentum“ steht bei +71,3 %, und beide Zahlen passen zu 20 statt 24 Monaten.
3. Auf einer Aktienliste von vor Testbeginn fällt „Firmenzahlen plus Momentum“ von +71 % auf +46 % (MSCI World: +41 %) und das Mittel der vier lernenden Aktien-Bots von +161 % auf +12 %. Wie viel davon genau auf das Rückschauwissen entfällt, lässt sich mit diesen Daten nicht sicher trennen.

## Welche Zahl gehört zu welchem Bot?

| Bot | Screenshot 24.12. | Nachgerechnet (20 Monate, 2.000 €) |
|---|---|---|
| Firmenzahlen plus Momentum | +71,3 % | +71,3 % |
| Günstige Firmen | +20,4 % | +20,4 % |
| Profitable Firmen | +16,7 % | +16,7 % |
| Stetig statt sprunghaft | +34,9 % | +34,9 % |
| Schwankungsbremse | +26,0 % | +26,0 % |
| Günstig, profitabel und stabil | +59,8 % | +63,3 % |
| Momentum (Schnitt aus 12) | +61,2 % | +63,3 % |
| Momentum ohne den Markt | +5,0 % | +6,8 % |
| Verlierer des Monats | −24,5 % | −23,7 % |
| **Lernendes Modell (Schnitt aus 6)** | **+86,4 %** | **+112,4 %** |

- Gesucht wurde über 12 bis 23 Monate und fünf Budgets. Fünf von zehn Werten stimmen bei 20 Monaten und 2.000 € auf die Nachkommastelle. Dass dies deine Einstellung ist, ist daraus geschlossen, nicht abgelesen.
- 24 Monate lassen sich nicht einstellen: `service.py:1108` erlaubt höchstens 23.
- Der Zeitraum ist damit 28.04.2025 bis 24.12.2026. Er beginnt kurz nach dem Kurssturz vom April 2025. Der MSCI World schaffte darin +41,2 %, über 23 Monate nur +24,8 %.
- Die Abweichung beim lernenden Modell ist nicht aufgeklärt, siehe „Nicht prüfbar“.

## Befunde

### Bewiesen

| # | Fehler | Schwere | Beleg | Richtung und Effekt | Fix |
|---|---|---|---|---|---|
| 1 | Heutige Aktienliste rückwirkend benutzt | hoch | `universe.py:8-168`, `service.py:143-147` | Schönt. Von 196 Aktien standen 79 nicht in den beiden alten Indexlisten, darunter Micron, Palantir, Aixtron, Lam Research und Palo Alto. Der Mechanismus ist bewiesen, die Höhe nur geschätzt (Test unten). | Werteliste mit Ein- und Austrittsdatum je Index |
| 2 | Verschwundene oder selten gehandelte Werte fallen aus der ganzen Historie | mittel | `market.py:229-232`, `market.py:403-404`, `market.py:365-367` | Schönt eher. Es zählt der Handel der letzten 30 Tage, also heutiges Wissen. In diesem Lauf fehlte dadurch AstraZeneca. Ausfälle stehen nur in den Einstellungen. | Werte bis zum letzten Kurs behalten, Ausfälle am Ergebnis anzeigen |
| 3 | Verschwindet ein gehaltener Wert, stimmt sein Betrag nicht mehr. Kennt Yahoo ihn nicht mehr, bleibt er mit dem letzten Kurs für immer im Depot und lässt sich nie verkaufen. Fällt er aus der Werteliste, wird er zum Einstandspreis ausgezahlt. (Korrigiert: Zuerst stand hier, es gebe immer den Einstandspreis zurück.) | mittel, nur im Live-Betrieb | `engine.py:79`, `service.py:379-380` | Der zweite Fall schönt: Aus einem Verlust wird ±0 %. Im Rückblick kommt keiner von beiden vor. | Letzten Kurs ansetzen, bei Insolvenz 0 |
| 4 | Falsche Tageskurse bei Lam Research und UPS (Xetra) | mittel | Daten: Lam 06.11.2025 67,83 € Tageskurs, 139,76 € Stundenkurs, am 07.11. springt der Tageskurs auf 134,58 €. `market.py:249-255` prüft das nicht. | Schönt die Lernenden. Der Bot sieht einen Anstieg von 98 %, den es nicht gab. Repariert sinkt der Schnitt der 6 von +112 % auf +94 %. | Tages- gegen Stundenkurs prüfen, Abweichungen sperren |
| 5 | Buchwert je Aktie wird durch einen Kurs geteilt, der um spätere Dividenden gekürzt ist | niedrig | `strategies.py:498`, `market.py:254` | Echter Look-ahead, aber klein: „Firmenzahlen plus Momentum“ +70,9 % statt +71,3 %, „Günstig, profitabel und stabil“ +64,0 % statt +63,3 %. | Unbereinigten Kurs verwenden |
| 6 | Falsche Dividendenbereinigung bei Novo Nordisk | niedrig | Daten: Faktor am 27.03.2026 24,9 % statt 3,3 %. Über `market.py:167-168` in den Signalen. | Nur Signale, nicht der Kontostand. Ohne Novo ändern sich die lernenden Aktien-Bots um −18 bis +3 Punkte. | Faktor selbst aus den Dividenden rechnen |
| 7 | Abspaltungen werden nicht gutgeschrieben | niedrig | Thyssenkrupp und Continental: Tageskurse bereinigt, Stundenkurse nicht. `engine.py:112-115` kennt nur Dividenden. | Verschlechtert die Rendite | Sonderausschüttung buchen |
| 8 | Rückblick und Live-Betrieb füllen Lücken verschieden | niedrig | `market.py:424` ergänzt fehlende Tageskerzen nur für die letzten 60 Stundenkerzen | Unklar. Kein Look-ahead, aber andere Signale als live. | Lücken überall ergänzen |
| 9 | Neue Bots und eine neue Werteliste werden rückwirkend gerechnet | mittel | `service.py:334-344`, `service.py:288-298` | Schönt die Rangliste. Die Oberfläche trennt Rückblick und Live nur im Verlauf und im Filter „Live“. | Rangliste standardmäßig ab Live-Beginn |

### Verdacht

| Punkt | Warum | Stärke |
|---|---|---|
| Auswahl unter vielen Varianten | 144 Varianten, davon 94 ohne Hebel und ohne Vergleichsbots, mal 10 Budgets. Es gibt keinen unberührten Testzeitraum. Wer den Besten ansieht, sieht auch Glück. | hoch |
| Auswahl der ETF-Gruppen am Testergebnis | Kommentar in `universe.py:118-119`: Die zusätzlichen ETFs blieben bei den alten Bots außen vor, weil sie „in beiden Testjahren“ schadeten. | mittel, betrifft „alle“ und „etf“ |
| Glück mit der Bilanzverzögerung | 120 Tage bringen +71 %, 90 Tage +48 %. Die 120 Tage sind vorsichtiger und mit der EU-Frist begründet, also kein Look-ahead. Rund 24 Punkte hängen aber daran, welcher Bericht an wenigen Quartalsterminen gilt. | mittel |
| Zu enge Spreads bei US-Aktien | Fast alle Trades laufen um 9 Uhr, wenn die US-Börsen geschlossen sind. Angesetzt sind meist 7 bis 14 Basispunkte. Die Ordergröße wird nicht gegen den Umsatz geprüft, im Median 299.000 € am Tag je US-Aktie. | niedrig bei 2.000 €, spürbar bei 50.000 € |

### Geprüft und sauber

- **Kein Kauf zum Signalkurs:** Das Signal entsteht zum Schluss, gehandelt wird zur nächsten Eröffnung (`engine.py:83` und `engine.py:149`). Alle Trades der sieben untersuchten Bots liegen exakt auf Eröffnung ± Spread.
- **Kein Zukunftswissen aus späteren Kursen:** kein `shift(-1)`, kein `bfill`, keine zentrierten Fenster, keine Normalisierung über den ganzen Zeitraum (`strategies.py:286` rechnet je Tag).
- **Lernendes Modell:** Die Zielwerte nutzen zwar künftige Kurse, gelernt wird aber nur aus Zeilen, deren Ergebnis am Stichtag schon feststand (`strategies.py:331`, Training bis `t - h`). Die Aussage aus dem Chat stimmt also.
- **Buchhaltung:** kein negatives Bargeld ohne Hebel, keine doppelten Positionen. Eine unabhängige Nachrechnung aus Trades und Dividenden trifft das Endkapital auf den Cent.
- **Dividenden und Splits:** einmal gutgeschrieben, bei den geprüften US-Aktien in Euro umgerechnet, Splits in Stundenkursen richtig. Ausnahmen stehen oben.
- **Währung:** Werte, die nicht in Euro notieren, werden abgelehnt (`market.py:227-228`).
- **Stop und Limit in derselben Kerze:** gibt es nicht. Der Knock-out der Hebel-Bots wird nur zum Stundenschluss geprüft (`engine.py:125`).
- **News und LLM:** fließen in kein Signal ein.
- **Einstellungen der lernenden Bots:** stehen unverändert seit dem ersten Commit, als laut Projektchat nur künstliche Kurse vorlagen.

## Testergebnisse

Alle Werte mit 2.000 €, ohne Hebel, nach Gebühren und Spread, vor Steuern. Sharpe ohne risikofreien Zins, wie im Repo.

### Basis und Vergleich (Test F)

| | 20 Monate: Rendite | Drawdown | Sharpe | 23 Monate: Rendite | Drawdown | Sharpe |
|---|---|---|---|---|---|---|
| **Firmenzahlen plus Momentum** | +71,3 % | −13,4 % | 1,90 | +64,0 % | −22,3 % | 1,42 |
| Lernend 5T/500T, Top 5 | +135,6 % | −42,8 % | 1,33 | +127,7 % | −42,8 % | 1,14 |
| Lernend 10T/500T, Top 3 | +164,0 % | −58,0 % | 1,31 | +148,6 % | −58,0 % | 1,12 |
| Lernend 5T/250T, Top 3 | +224,2 % | −36,1 % | 1,65 | +161,7 % | −36,2 % | 1,25 |
| Lernend 21T/750T, Top 5 | +121,1 % | −44,6 % | 1,23 | +139,1 % | −44,6 % | 1,18 |
| Lernend, ETFs | +26,0 % | −27,8 % | 0,69 | +27,0 % | −27,8 % | 0,63 |
| Lernend, ETFs und Rohstoffe | +3,6 % | −34,2 % | 0,23 | −22,8 % | −34,3 % | −0,21 |
| MSCI World ETF (EUNL) | +41,2 % | −7,4 % | 1,72 | +24,8 % | −23,3 % | 0,84 |
| Welt-Momentum ETF (IS3R) | +32,6 % | −23,0 % | 0,90 | +19,6 % | −26,0 % | 0,52 |
| Alle Aktien der Liste, gleich gewichtet* | +39,6 % | −11,0 % | 1,49 | +37,0 % | −18,8 % | 1,14 |

*50.000 €, mit Spread, ohne Gebühr. Beide ETFs legen Dividenden selbst wieder an.

### A. Zukunftstest

103 Bots, sechs Stichtage (14.03.2025, 16.07.2025, 05.11.2025, 27.02.2026, 10.06.2026, 02.10.2026).

- **Kurse nach dem Stichtag verfälscht:** 0 Abweichungen an allen Stichtagen.
- **Kurse nach dem Stichtag gelöscht:** 0 Abweichungen an fünf Stichtagen. Am 05.11.2025 wichen 27 Bots ab.
- **Ursache der 27:** Befund 8. Yahoo fehlen Tageskerzen für Lam Research und UPS. Ohne diese beiden Werte sind es 0 Abweichungen. Das ist also kein Look-ahead.
- Werte, die am Stichtag noch keine 50 Stundenkerzen hatten, wurden in beiden Läufen weggelassen.
- Befund 5 kann dieser Test nicht sehen, weil die Tageskurse beim Kürzen schon bereinigt waren.

### B. Ausführung später

| 20 Monate | Basis | 1 Tag | 2 Tage | 5 Tage |
|---|---|---|---|---|
| Firmenzahlen plus Momentum | +71,3 % | +70,4 % | +69,2 % | +62,7 % |
| Lernend 5T/500T | +135,6 % | +118,8 % | +90,8 % | +56,7 % |
| Lernend 10T/500T | +164,0 % | +169,8 % | +204,4 % | +112,7 % |
| Lernend 5T/250T | +224,2 % | +193,9 % | +111,2 % | +87,1 % |
| Lernend 21T/750T | +121,1 % | +93,6 % | +108,7 % | +46,3 % |

Ein Tag Verzögerung lässt keinen Bot einbrechen. Das spricht gegen einen Fehler bei der Ausführung. Die Lernenden verlieren danach deutlich, was zu kurzen Prognosen und wenigen großen Treffern passt.

### C. 200 Zufallsläufe

Gleiche Aktienliste, Termine, Zahl der Wechsel und Positionsgröße, 20 Monate.

| | Bot | Zufall Median | Zufall 5 bis 95 % | Rendite besser als | Sharpe besser als |
|---|---|---|---|---|---|
| Firmenzahlen plus Momentum | +71,3 % | +32,2 % | +7 bis +82 % | 92,0 % | 89,0 % |
| Lernend 5T/500T | +135,6 % | +12,1 % | −16 bis +53 % | 100 % | 92,0 % |
| Lernend 10T/500T | +164,0 % | +22,1 % | −19 bis +93 % | 99,5 % | 84,0 % |
| Lernend 5T/250T | +224,2 % | +12,2 % | −22 bis +80 % | 100 % | 94,0 % |
| Lernend 21T/750T | +121,1 % | +16,4 % | −15 bis +69 % | 99,5 % | 84,0 % |

„Firmenzahlen plus Momentum“ liegt innerhalb der Zufallsspanne. Die Lernenden liegen bei der Rendite darüber, gemessen am Risiko nicht klar. Auch der Zufall wählt hier aus der heutigen Liste.

### D. Kosten je Trade (statt des Spreads, dazu 1 € Gebühr, 20 Monate)

| | 0 bp | 10 bp | 25 bp | 50 bp |
|---|---|---|---|---|
| Firmenzahlen plus Momentum | +72,1 % | +71,1 % | +69,5 % | +67,0 % |
| Lernend 5T/500T | +147,6 % | +135,6 % | +125,4 % | +99,7 % |
| Lernend 10T/500T | +174,5 % | +163,7 % | +148,5 % | +124,9 % |
| Lernend 5T/250T | +247,4 % | +225,8 % | +202,9 % | +156,4 % |
| Lernend 21T/750T | +131,0 % | +121,5 % | +108,0 % | +86,6 % |

### E. Ohne die besten Trades (20 Monate)

| | Basis | Ohne die 3 besten Trades | Neu gerechnet ohne die 3 besten Aktien |
|---|---|---|---|
| Firmenzahlen plus Momentum | +71,3 % | +42,9 % | +48,8 % |
| Lernend 5T/500T | +135,6 % | +44,3 % | +24,8 % |
| Lernend 10T/500T | +164,0 % | −19,8 % | +46,0 % |
| Lernend 5T/250T | +224,2 % | +110,3 % | +29,5 % |
| Lernend 21T/750T | +121,1 % | +16,5 % | +16,5 % |

Micron ist bei allen vier lernenden Aktien-Bots der größte Einzelgewinn.

### Bilanzdaten

| Verzögerung (20 Monate) | 0 Tage | 60 Tage | 90 Tage | 120 Tage (Repo) | 180 Tage |
|---|---|---|---|---|---|
| Firmenzahlen plus Momentum | +39,7 % | +45,7 % | +47,6 % | +71,3 % | +71,3 % |
| Günstig, profitabel und stabil | +41,6 % | +59,9 % | +63,4 % | +63,3 % | +60,5 % |
| Günstige Firmen | +18,9 % | +24,4 % | +24,4 % | +20,4 % | +20,4 % |
| Profitable Firmen | +25,3 % | +14,7 % | +14,7 % | +16,7 % | +16,4 % |

- Es sind Jahres-, keine Quartalszahlen. Der Code rechnet mit 120 Tagen ab Stichtag (`market.py:25`, `strategies.py:491`).
- Yahoo liefert 4 Berichte bei 182 Aktien und 5 bei 13. Die ältesten Stichtage liegen in 2021 bis 2023. Für 20 Monate reicht das.
- Fehlt eine Kennzahl, bekommt die Aktie keine Punkte und wird nicht gekauft. Am 28.04.2025 waren 178 Aktien bewertbar. Berichte verfallen nach 620 Tagen (`strategies.py:501`).

### Survivorship-Bias, getrennt geprüft

Alte Liste: Euro Stoxx 50 vom April 2023 (STOXX-Datenblatt) und S&P 100 von Ende 2024. Die S&P-Liste war aus dem Gedächtnis rekonstruiert und ist inzwischen aus den Mitteilungen von S&P belegt, bis auf Intuitive Surgical, das erst am 24.03.2025 dazukam. 131 von 149 Werten hatten genug Kurse.

| | Heutige Liste (196) | Alte Liste (131) | Nur Werte in beiden (116) | 116 zufällige der heutigen Liste, Median (10 bis 90 %) |
|---|---|---|---|---|
| Firmenzahlen plus Momentum, 20 M | +71,3 % | +46,2 % | +50,8 % | +61 % (+46 bis +74 %) |
| Firmenzahlen plus Momentum, 23 M | +64,0 % | +32,6 % | +36,5 % | +61 % (+40 bis +73 %) |
| 4 lernende Aktien-Bots, 20 M | +161,2 % | +11,8 % | +17,2 % | +84 % (+5 bis +163 %) |
| 4 lernende Aktien-Bots, 23 M | +144,3 % | −9,2 % | −7,1 % | +82 % (0 bis +170 %) |

Ein Teil des Einbruchs kommt schon daher, dass die Liste kürzer ist. Von 30 zufällig gekürzten Listen lagen je nach Bot und Zeitraum 1 bis 6 so tief wie die Werte aus beiden Listen. Das deutet auf Rückschauwissen als weitere Ursache hin, beweist die Höhe aber nicht. Sicher ist: Die Lernenden hängen extrem an einzelnen Aktien der Liste.

### Empfindlichkeit

28 Läufe mit 0,1 % Zufallsrauschen auf den Tageskursen: „Firmenzahlen plus Momentum“ +69 bis +75 %, Schnitt der sechs Lernenden +97 bis +117 %, einzelne Lernende bis zu 100 Punkte auseinander (5T/250T: +140 bis +244 %).

## Datenfluss

Gemeinsamer Weg: Yahoo → `Feed` (`market.py:201`) → SQLite → `Market.load` (`market.py:397`) → `compute` (`strategies.py`) → `Exchange._decide` → Eröffnung der nächsten Kerze in `_fill` → Kapital je Stunde → Rangliste (`service.py:445`).

| Datenfeld | Bezieht sich auf | Real verfügbar | Im Code nutzbar ab |
|---|---|---|---|
| Stundenkurse | Beginn der Stunde | Ende der Stunde + 15 Min. | nächste Kerze |
| Tageskurse, um Dividenden bereinigt | Handelstag | nach 17:35 Uhr + 15 Min. | nächste Eröffnung |
| Bereinigungsfaktor | alle späteren Dividenden | erst nachträglich | sofort. Bei Kursverhältnissen harmlos, sonst Befund 5 |
| Dividenden | Ex-Tag | vorher bekannt | Ex-Tag |
| Jahresabschluss | Bilanzstichtag | meist 30 bis 120 Tage später | Stichtag + 120 Tage |
| Korrigierte Abschlüsse | Bilanzstichtag | unbekannt | als wäre es die erste Fassung |
| Letzter Kurs (`regularMarketPrice`) | jetzt | jetzt | nur Anzeige und Mitteilungen |
| Werteliste | Dezember 2026 | Dezember 2026 | rückwirkend, Befund 1 |

| Bots | Signal aus | Entscheidung |
|---|---|---|
| Firmenzahlen (4) | Jahresabschluss, Tageskurs, teils 12-Monats-Anstieg | je Quartal |
| Lernendes Modell (6) | 11 Kennzahlen aus Tageskursen | lernt monatlich, handelt wöchentlich |
| Momentum, Dual Momentum, Jahreshoch, Faktor-Mix, Ruhige Werte und Studien-Bots | Tageskurse | wöchentlich oder monatlich |
| Trend, Ausbruch, RSI, Bollinger, MACD | Tageskurse | täglich |
| Stundentrend, Stundenausbruch, Stunden-RSI | Stundenkurse | stündlich |
| Monatswechsel, Halten | Kalender oder keins | fest |
| Folge den Besten, Sweetspot, Kombis | Gewichte der anderen Bots | wöchentlich, Kombis je nach Bestandteil |

### Yahoo-Abrufe

Das Repo nutzt **kein** yfinance, sondern ruft Yahoo direkt ab. `.info`, `.fast_info` und `auto_adjust` gibt es daher nicht.

| Datei:Zeile | Abruf | In Signalen? |
|---|---|---|
| `market.py:226` | Stundenkurse, 725 Tage | ja, unbereinigt |
| `market.py:250` | Tageskurse, 5 Jahre | ja, mit `adjclose` bereinigt |
| `market.py:277` | 5-Minuten-Kurse | nein, nur Graphen |
| `market.py:302` | Jahresabschlüsse | ja, mit 120 Tagen Verzögerung |
| `about.py:97` | Nachrichten | nein |
| `__main__.py:13` | Test mit SAP | nein |

## Nicht prüfbar

| Was | Was fehlt |
|---|---|
| Warum das lernende Modell bei dir +86,4 % statt +112,4 % zeigt. Repariert man Befund 4, sind es +94 %. Vermutlich hat dein Server etwas andere Tageskurse oder Werte gespeichert. | Kopie der Datenbank `simbroker.db` vom Server |
| Nachträglich korrigierte Bilanzen | Abschlüsse in der ersten Fassung, zum Beispiel SEC EDGAR für US-Firmen |
| Genaue Höhe des Survivorship-Bias | Amtliche Indexmitglieder je Tag samt Kursen verschwundener Aktien. 18 alte Indexwerte hatten bei Yahoo keine ausreichenden Euro-Kurse, 2 weitere (CRH, Flutter) wurden nicht abgefragt. |
| Echte Spreads um 9 Uhr | Geld- und Briefkurse deines Brokers |
| Ob ein Vorteil von Dauer ist | Ein unberührter Zeitraum, also Live-Ergebnisse ab jetzt |

## Original vorher und nachher

| | Vorher | Nachher |
|---|---|---|
| Commit | `1ccbafb49624246d9022cd6b3c809cf4c6cce9c1` | gleich |
| Branch | `claude/project-thread-cg9t07` | gleich |
| `git status` | nothing to commit, working tree clean | gleich |
| Prüfsummen aller Dateien außerhalb von `.git` | aufgenommen | identisch |

- Neu ist nur der Branch `audit-backtest` samt Worktree. Nicht committete Änderungen gab es nicht.
- „Original“ meint die Kopie des Repos in der Cloud-Umgebung. Dein Server und dein Rechner wurden nicht berührt. Ob dort nicht committete Änderungen liegen, ist von hier nicht sichtbar.
- Absolute Pfade oder Umgebungsvariablen auf das Original gab es nicht: Der Datenordner ist relativ (`__main__.py:21`). Es war keine Änderung am Code nötig. Der Dienst selbst wurde nie gestartet.

## Fixes nach Wichtigkeit

1. Werteliste mit Ein- und Austrittsdatum, damit ein Bot nur Werte kaufen kann, die damals im Index standen (Befund 1).
2. Verschwundene Werte zum letzten Kurs statt zum Einstand auflösen (Befund 3) und in der Historie behalten (Befund 2).
3. Datenprüfung: Tages- gegen Stundenkurse und Bereinigung gegen Dividenden (Befunde 4, 6, 7, 8).
4. Rangliste standardmäßig ab Live-Beginn, dazu MSCI World und Zufallsspanne neben jeder Rendite (Befund 9, Overfitting).
5. Buchwert mit unbereinigtem Kurs rechnen (Befund 5).
6. Höhere Kosten für US-Aktien vor 15:30 Uhr und eine Grenze für die Ordergröße.

Alle sechs sind auf dem Branch `audit-backtest` umgesetzt.

## Nachstellen

In `audit/`: `snapshot.py` und `pit_fetch.py` laden die Daten einmal, `match.py` ordnet die Screenshots zu, `test_a.py` ist Test A, `t_basic.py` B, D, E, F und Buchhaltung, `t_random.py` Test C, `t_pit.py` und `t_control.py` die Werteliste, `t_robust.py` Datenfehler und Empfindlichkeit. Diese Skripte gehören zum Stand `1ccbafb`. Für den neuen Code gelten `t_fixes.py` und `test_a.py`.
