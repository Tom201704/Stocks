#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Wann ist der naechste Abruf-Slot? — die Zeitrechnung der Abruf-Kette.

Der Workflow laeuft seit dem 12.12.2026 nicht mehr als Einzelabruf je
Cron-Slot, sondern als LANGLAEUFER: ein Lauf haelt mehrere Stunden durch und
ruft zur immer gleichen Minute jeder Stunde ab. Grund steht in README.md —
GitHub hat von rund 38 geplanten Slots nur 2 gestartet (5 %).

⚠ HERAUSGELOEST, NICHT INLINE IM YAML. Eine Zeitrechnung in einem
`run: |`-Block ist von keinem Test erreichbar, und genau an Zeitfenstern
vertut man sich (Sommerzeit, Wochenende, letzter Slot des Tages). Hier ist
sie aufrufbar und hat Proben.

Aufruf aus dem Workflow:

    python naechster_slot.py          # Sekunden bis zum naechsten Slot, sonst -1

Nur Standardbibliothek — wie update.py.
"""

import datetime
import sys

# ── Das Abruf-Fenster, in UTC ────────────────────────────────────────────
#
# ⚠ DAS FENSTER DECKT BEIDE ZEITZONEN DER US-BOERSE.
#   Winter (EST, UTC-5): 14:30 – 21:00 UTC
#   Sommer (EDT, UTC-4): 13:30 – 20:00 UTC
# Mit 14..21 liegt in JEDER Jahreszeit die ganze Sitzung drin plus ein Slot
# nach Boersenschluss, der die fertige Tagesbar holt. Ein Slot vor der
# Oeffnung (im Winter 14:17) schadet nicht: `update.py` verwirft eine
# laufende Kerze ohnehin und schreibt dann die letzte fertige Bar.
#
# ⚠ AUSSERHALB GIBT ES NICHTS ZU HOLEN. Nachts und am Wochenende liefert
# Yahoo dieselbe fertige Bar; ein Abruf wuerde nur `geholt` fortschreiben
# und einen Commit erzeugen. Das Fenster ist also keine Sparmassnahme am
# falschen Ende, sondern deckt genau den Zeitraum ab, in dem eine neue Zahl
# entstehen kann.
FENSTER_VON_UTC = 14
FENSTER_BIS_UTC = 21

# ⚠ MUSS ZUR CRON-MINUTE IN update.yml PASSEN — sonst springt die Kette beim
# ersten Slot um bis zu eine Stunde gegen den Cron-Start. Eine Testprobe
# vergleicht beide.
SLOT_MINUTE = 17

# ⚠ Wochentag in UTC, wie der GitHub-Cron (`1-5`). Freitag 22:00 UTC ist
# dort bereits Samstag — hier ebenso, damit Kette und Cron dasselbe Fenster
# meinen.
WERKTAGE = (0, 1, 2, 3, 4)   # Mo..Fr, datetime.weekday()


def slots_des_tages():
    """Die Abruf-Stunden eines Werktags, aufsteigend."""
    return list(range(FENSTER_VON_UTC, FENSTER_BIS_UTC + 1))


def naechster_slot(jetzt=None):
    """Der naechste Abruf-Zeitpunkt NACH `jetzt`, oder None.

    ⚠ Gibt NUR Slots des LAUFENDEN Tages zurueck. Der naechste Tag gehoert
    einem neuen Lauf — eine Kette, die ueber Nacht schlaeft, waere genau die
    Dauerschleife, die GitHubs Nutzungsbedingungen als unverhaeltnismaessige
    Serverlast nennen (siehe README.md).
    """
    now = jetzt or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        raise ValueError("naechster_slot braucht eine Zeit MIT Zeitzone (UTC)")
    if now.weekday() not in WERKTAGE:
        return None
    for h in slots_des_tages():
        t = now.replace(hour=h, minute=SLOT_MINUTE, second=0, microsecond=0)
        if t > now:
            return t
    return None


def sekunden_bis_slot(jetzt=None):
    """Sekunden bis zum naechsten Slot, oder None wenn heute keiner mehr kommt."""
    now = jetzt or datetime.datetime.now(datetime.timezone.utc)
    t = naechster_slot(now)
    if t is None:
        return None
    # ⚠ Aufgerundet: eine halbe Sekunde zu frueh aufzuwachen laesst die
    # Schleife denselben Slot ein zweites Mal sehen.
    return int((t - now).total_seconds() + 0.999)


def im_fenster(jetzt=None):
    """Liegt `jetzt` innerhalb des Abruf-Fensters (ohne Minutenraster)?

    Nur fuer die Protokollzeile — die Schleife entscheidet ueber
    `sekunden_bis_slot`, damit es dafuer nur EINE Quelle gibt.
    """
    now = jetzt or datetime.datetime.now(datetime.timezone.utc)
    return now.weekday() in WERKTAGE and FENSTER_VON_UTC <= now.hour <= FENSTER_BIS_UTC


def main():
    s = sekunden_bis_slot()
    # ⚠ -1 statt leer: ein leerer String waere in der Bash-Schleife von einem
    # abgestuerzten Aufruf nicht zu unterscheiden.
    print(s if s is not None else -1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
