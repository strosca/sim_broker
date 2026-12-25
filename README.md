# Sim-Broker

Virtuelle Börse, auf der viele Trading-Bots gleichzeitig mit echten Aktien- und ETF-Kursen handeln. Jede Strategie läuft in mehreren Varianten und mit zehn Startbudgets von 1.000 bis 50.000 Euro. Jeder Bot hat sein eigenes Geld und Portfolio.

## Installieren (Debian 13)

```bash
git clone https://github.com/strosca/sim_broker.git
cd sim_broker
sudo bash install.sh
```

Am Ende steht die Adresse, normalerweise `http://<server>:8420`. Ist der Port belegt, nimmt das Skript den nächsten freien. Mit `sudo PORT=9000 bash install.sh` legst du ihn selbst fest.

Aktualisieren: `sudo bash update.sh`. Startet die neue Version nicht, läuft die alte weiter.

Auf dem iPhone die Adresse in Safari öffnen und über Teilen zum Home-Bildschirm hinzufügen.

## So wird gerechnet

- **Kurse:** Yahoo Finance, 298 Aktien, ETFs und Rohstoffe in Euro (Xetra und Heimatbörsen im Euroraum), stündlich, rund 15 Minuten verzögert.
- **Graphen:** Zeiträume bis rund einen Monat zeigen 5-Minuten-Kurse, längere Stundenkurse. Yahoo liefert 5-Minuten-Kurse nur für 60 Tage, der Server hebt sie danach dauerhaft auf. Gehandelt wird damit nicht (`simbroker/fine.py`).
- **Auswahl:** Die bisherigen ETF-Bots wählen aus 28 großen Aktien-ETFs. Länder-, Branchen- und Themen-ETFs, Anleihen und Rohstoffe kaufen nur Bots mit der Auswahl „ETFs und Rohstoffe“ oder „Rohstoffe“ (`simbroker/universe.py`).
- **Aktien von damals:** Rückwirkend darf ein Bot eine Aktie nur kaufen, solange sie im Euro Stoxx 50, im DAX oder im S&P 100 stand. Seit dem 23.12.2026, als die Werteliste feststand, darf er alle Aktien der Liste kaufen, eigene Werte ab dem Tag, an dem du sie hinzufügst. Für ETFs gibt es keine solchen Daten, ihre Auswahl stammt von 2026 (`simbroker/members.py`).
- **Seltene und verschwundene Werte:** Bots kaufen nur, was in den letzten 30 Tagen mindestens 60 Stundenkerzen hatte. Kommt 14 Tage lang kein Kurs, bucht der Server die Position zum letzten Kurs aus.
- **Datenprüfung:** Tageskurse werden gegen die Stundenkurse geprüft und falsche ersetzt. Um Dividenden bereinigt der Server selbst, weil Yahoos Bereinigung bei einzelnen Werten falsch ist. Abspaltungen, die Yahoo nur im Tageskurs herausrechnet, bekommt der Halter gutgeschrieben.
- **Handel:** Ein Signal zum Schluss einer Kerze wird zur Eröffnung der nächsten ausgeführt. Rückrechnung und Live-Betrieb nutzen denselben Code.
- **Kosten:** 1 Euro je Trade wie bei Trade Republic, dazu je nach Wert 0,01 bis 0,10 % Abstand zwischen Mittelkurs und Ausführungskurs. Bei US-Aktien ist es das Dreifache, solange die Börse in New York geschlossen ist. Ein Kauf ist auf 5 % des üblichen Tagesumsatzes der Aktie begrenzt. Beide Werte sind Schätzungen (`simbroker/engine.py`, `simbroker/market.py`). Steuern sind nicht enthalten.
- **Hebel:** 2× und 3× auf Kredit mit 6 % Zins im Jahr. Fällt das Eigenkapital unter 10 % der Position, wird alles verkauft.
- **Speicher:** Alle Kurse bleiben in der Datenbank. Nach einem Update oder Neustart laufen die Bots sofort damit weiter, geladen wird nur, was seit dem letzten Abruf fehlt.
- **Risiko:** Klasse 1 bis 7 nach der Rechenweise der EU-Basisinformationsblätter, 1 bis 5 Sterne nach dem Prinzip von Morningstar, dazu die einzelnen Kennzahlen auf der Seite jedes Bots (`simbroker/risk.py`).
- **Sweetspot:** Gewinn geteilt durch den größten Rückgang im selben Zeitraum. Gezeigt werden nur Bots, die den MSCI World schlagen.
- **Kombinierte Bots:** „Kombi“ teilt das Geld fest auf mehrere Strategien auf, „Sweetspot Top n“ kopiert die Bots mit dem besten Verhältnis von Gewinn zu Rückgang.
- **Ideen:** Die Übersicht zeigt, worauf die Top 10 setzen, mit Gründen, Verkaufsregeln und einer Rückschau über alle Wochen, jeweils nur mit dem Wissen von damals. Der Stop nach Schwankung ist die einzige Angabe, die keine Regel der Bots ist (`simbroker/ideas.py`).
- **Erklärungen:** Jeder Bot hat einen Artikel mit seinen Regeln und zwei Beispielen aus seinen eigenen Trades (`simbroker/explain.py`).
- **Labs:** Ordnet jeder Methode die Forschung dazu zu, mit Link und dem Ergebnis der Bots hier (`simbroker/labs.py`). Die Einstellungen der Labs-Bots stammen aus den Studien und wurden nicht nach dem besten Ergebnis ausgesucht.
- **Firmenzahlen:** Jahresabschlüsse von Yahoo, einmal je Woche nachgesehen. Ein Bot darf sie erst 120 Tage nach dem Stichtag kennen, auch rückwirkend. Der Buchwert wird mit dem Kurs verglichen, wie er damals an der Börse stand. Yahoo nennt den heutigen Stand der Abschlüsse, spätere Korrekturen stecken also darin.
- **Logos und Nachrichten:** Der Server holt Logos beim Icon-Dienst von Google und speichert sie. Nachrichten kommen über Yahoo, nur von Redaktionen wie dpa-AFX, Reuters und Handelsblatt (`simbroker/about.py`).
- **Rangliste:** Sie zeigt zuerst nur die Zeit seit Live-Beginn. Neben jeder Rendite stehen der MSCI World und die Spanne, in der 90 von 100 Zufallsdepots aus denselben Werten liegen (`simbroker/luck.py`).
- **Live:** Die gestrichelte Linie im Verlauf trennt Rückrechnung und Live-Betrieb.

## Betrieb

| Was | Wo |
|---|---|
| Protokoll | `journalctl -u sim-broker -f` |
| Kursabruf testen | `cd /opt/sim-broker/app && python3 -m simbroker --check` |
| Port ändern | `sudo PORT=9000 bash install.sh` |
| Daten | `/var/lib/sim-broker`, in den Einstellungen verschiebbar |

Für eine externe Festplatte einmal den Ordner anlegen, danach den Pfad in den Einstellungen eintragen:

```bash
sudo mkdir -p /mnt/hdd/sim-broker && sudo chown sim-broker /mnt/hdd/sim-broker
```

## Mitteilungen aufs Handy

Die Glocke auf der Seite eines Bots meldet dessen Käufe und Verkäufe mit Preis und Rendite, für das gerade gewählte Startbudget. Der Server schickt sie per Web Push direkt an den Dienst des Browsers (beim iPhone Apple), verschlüsselt und ohne weitere App (`simbroker/push.py`).

Handys erlauben das nur über HTTPS. Mit Tailscale auf Server (installiert oder als Docker-Container) und Handy:

```bash
sudo bash https.sh
```

Die angezeigte Adresse in Safari öffnen, zum Home-Bildschirm hinzufügen, von dort öffnen und in den Einstellungen unter „Mitteilungen aufs Handy“ einschalten. Zum Empfangen muss das Handy nur im Internet sein, das VPN braucht erst das Antippen.

Trades zur Eröffnung um 9 Uhr kommen pünktlich, mit dem letzten bekannten Kurs. Trades im Lauf des Tages kommen rund 20 Minuten nach der vollen Stunde mit dem echten Ausführungskurs: Yahoo hält Kurse 15 Minuten zurück, danach braucht der Abruf aller Werte etwa 3 Minuten. In der Historie der App steht ein Trade erst, wenn seine Stundenkerze fertig ist.

## Zugriff

Die Oberfläche hat kein Passwort und antwortet nur Geräten aus dem privaten Netz (auch Tailscale).

## Entwickeln

```bash
PYTHONPATH=.:tests python3 -m unittest discover -s tests
python3 -m simbroker --data data
```

Neue Strategien kommen nach `simbroker/strategies.py`: Funktion, Eintrag in `FAMILIES`, Varianten in `defaults()`.
