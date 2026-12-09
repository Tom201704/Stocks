#!/usr/bin/env python3
"""Holt QQQ bei Yahoo, rechnet den 200-Tage-Schnitt und schreibt daten.json.

Laeuft in GitHub Actions, nicht im Browser. Grund ist CORS: Yahoo schickt
keinen `Access-Control-Allow-Origin`-Header, eine Seite auf github.io kann die
API also nicht selbst abrufen. Ein oeffentlicher CORS-Proxy waere die
Alternative — eine fremde Partei zwischen Datenquelle und Anzeige, die
ausfallen kann, ohne dass es jemandem auffaellt.

⚠ DER SCHLUSSKURS VON GESTERN IST DER RICHTIGE WERT, nicht der von heute.
`run_all._markt_lage` und `backtest.markt_ok_roh` entscheiden beide aus der
letzten FERTIGEN Tagesbar — ein laufender Handelstag ist kein Schlusskurs, und
eine Anzeige, die intraday hin- und herspringt, zeigt ein Signal, auf das man
nicht handeln kann. Genau der Look-ahead, der am 09.08. und 06.11.2026 je
zwei Tage Arbeit gekostet hat.

Deshalb wird die laufende Bar aus `bars` verworfen und `kurs`/`sma`/`ueber`
stehen immer auf der letzten FERTIGEN Bar. Der laufende Kurs wandert in den
Block `live` — die Anzeige stellt ihn waehrend der Sitzung nach vorne, gegen
die Schnitte, die sich ergaeben, wenn heute hier schliesst. Das ist eine
Entscheidung der ANZEIGE; was die Regel traegt, steht weiterhin oben.

Nur Standardbibliothek — in Actions soll nichts installiert werden muessen.
"""
import json
import os
import sys
import traceback
import urllib.request
from datetime import datetime, timezone

SYMBOL = os.environ.get("QQQ_SYMBOL", "QQQ")
SMA_N = int(os.environ.get("QQQ_SMA", "200"))
# ⚠ NUR `SMA_N` ENTSCHEIDET. 50 und 100 sind Kontext, kein zweites Signal:
# SMA100 als Marktfilter ist gemessen deutlich schlechter (8.6/6.3/6.9 % gegen
# 10.9/10.4/9.7 % ueber fuenf Regime), und die ODER-Regel mit dem Index-SMA50
# wurde am 07.11.2026 verworfen (Calmar 0.98 -> 0.62, Rueckgang 0/5 Fenster).
# Wer sie hier gleichwertig faerbt, baut eine zweite Ampel, die es nicht gibt.
SMA_NEBEN = [int(x) for x in
             (os.environ.get("QQQ_SMA_NEBEN", "50,100").split(",")) if x.strip()]
VERLAUF_TAGE = int(os.environ.get("QQQ_VERLAUF", "180"))
ZIEL = os.environ.get("QQQ_ZIEL", os.path.join(os.path.dirname(os.path.abspath(__file__)), "daten.json"))
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/"
       f"{SYMBOL}?range=2y&interval=1d&includePrePost=false")


def hole(url):
    # Yahoo antwortet ohne User-Agent mit 429. Ein generischer Client-Name,
    # keine Mailadresse — die Seite ist oeffentlich.
    req = urllib.request.Request(url, headers={
        "User-Agent": "gwgr-qqq-wacht/1.0 (+github pages)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


# ⚠ ZWEI VERSCHIEDENE ZEITPUNKTE, UND SIE DUERFEN NICHT IN DASSELBE FELD.
# `geholt` heisst "zuletzt ERFOLGREICH geholt" und traegt die Zeile "Zuletzt
# geprueft". Wer es auch bei einem Fehlschlag setzt, laesst die Seite
# behaupten, sie haette frische Zahlen.
#
# ⚠ WOZU DER VERMERK UEBERHAUPT: ohne ihn sind "der Lauf kam gar nicht" und
# "der Lauf kam und ist gescheitert" auf der Seite NICHT zu unterscheiden —
# beide lassen `geholt` stehen und committen nichts. Am 09.12.2026 stand die
# Seite 13 Stunden still, und genau diese Frage war nicht beantwortbar.
# Dieselbe Klasse wie "null Orders von TWS" gegen "kein Schutz".
def fehlschlag_vermerken(grund):
    """`versucht`/`fehler`/`fehler_seit` in die VORHANDENE daten.json legen.

    Gibt True zurueck, wenn geschrieben wurde. Ein erfolgreicher Lauf baut
    `out` frisch auf und raeumt die drei Felder damit von selbst weg — eine
    Stoerungsmeldung, die nach der Heilung stehen bliebe, waere eine
    Meldung, die immer kommt.
    """
    try:
        with open(ZIEL, encoding="utf-8") as f:
            alt = json.load(f)
    except Exception:
        # ⚠ Ohne brauchbare Vordatei gibt es nichts, worueber die Seite sich
        # taeuschen koennte — und eine Datei ohne `kurs`/`stand` saehe aus wie
        # "es gab noch nie einen Lauf". Dann lieber gar nichts schreiben.
        return False
    if not isinstance(alt, dict) or "geholt" not in alt:
        return False
    jetzt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # ⚠ `fehler_seit` bleibt beim ERSTEN Fehlschlag stehen. Sonst meldet die
    # Seite bei einem drei Tage alten Ausfall "letzter Versuch vor einer
    # Stunde" und verschweigt, wie lange es schon dauert.
    alt["fehler_seit"] = alt.get("fehler_seit") or jetzt
    alt["versucht"] = jetzt
    alt["fehler"] = (str(grund).strip().replace("\n", " ")[:200] or "unbekannt")
    with open(ZIEL, "w", encoding="utf-8") as f:
        f.write(json.dumps(alt, indent=1, allow_nan=False) + "\n")
    return True


def _fehlschlag(grund, code):
    print(f"FEHLSCHLAG: {grund}", file=sys.stderr)
    ok = fehlschlag_vermerken(grund)
    print("Vermerk in daten.json: " + ("geschrieben" if ok else
          "keine brauchbare Vordatei, nichts geschrieben"), file=sys.stderr)
    sys.exit(code)


def main():
    # QQQ_ROH zeigt auf eine gespeicherte Yahoo-Antwort. Nur fuer Tests und
    # fuer Rechner ohne brauchbaren Zertifikatsspeicher — in Actions nie
    # gesetzt, dort wird geholt.
    vorrat = os.environ.get("QQQ_ROH")
    if vorrat:
        with open(vorrat, encoding="utf-8") as f:
            roh = json.load(f)
    else:
        roh = hole(URL)
    res = (roh.get("chart") or {}).get("result") or []
    if not res:
        raise SystemExit(f"Yahoo lieferte kein Ergebnis: {str(roh)[:300]}")
    r = res[0]
    stamps = r.get("timestamp") or []
    closes = ((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []

    # ⚠ FEIERTAGE UND LUECKEN KOMMEN ALS null. Wer sie mitzaehlt, rechnet den
    # Schnitt ueber weniger als 200 echte Kurse oder bekommt None in die Summe.
    bars = [(t, c) for t, c in zip(stamps, closes) if c is not None]
    if len(bars) < SMA_N + 1:
        raise SystemExit(f"nur {len(bars)} Bars, fuer SMA{SMA_N} zu wenig")

    def tag(t):
        return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")

    # ⚠ LAUFENDEN HANDELSTAG VERWERFEN — aber nur den WIRKLICH laufenden.
    #
    # Die erste Fassung verglich das Datum der letzten Bar mit HEUTE und warf
    # sie weg, wenn beide gleich waren. Das ist an jedem Werktag nach
    # Boersenschluss FALSCH: die Bar von heute ist dann fertig, und der
    # damalige 22:40-UTC-Lauf (heute: jeder Lauf nach Boersenschluss)
    # haette durchgehend den Schlusskurs von GESTERN
    # veroeffentlicht. Gefunden am 07.11.2026 beim Nachrechnen der
    # Cron-Zeiten, nicht im Betrieb — am Samstag getestet, und samstags ist
    # die letzte Bar die von Freitag, also fiel es nicht auf.
    # ⚠ Es haette vollkommen gesund ausgesehen: gruener Lauf, Commit, Seite
    # ohne Warnung (ein Tag Rueckstand liegt unter der 4-Werktage-Schwelle).
    #
    # Jetzt entscheidet die SITZUNG, nicht der Kalender: unfertig ist die
    # letzte Bar nur, wenn sie auf denselben Tag faellt wie das Ende der
    # aktuellen regulaeren Sitzung UND dieses Ende noch in der Zukunft liegt.
    # Am Wochenende zeigt `currentTradingPeriod` auf die NAECHSTE Sitzung —
    # dann unterscheiden sich die Daten und Freitags Bar bleibt stehen.
    meta = r.get("meta") or {}
    reg = ((meta.get("currentTradingPeriod") or {}).get("regular") or {})
    schluss_ts = reg.get("end")
    letzte_ts = meta.get("regularMarketTime")
    if schluss_ts and letzte_ts:
        unfertig = (tag(bars[-1][0]) == tag(schluss_ts)
                    and int(letzte_ts) < int(schluss_ts))
    else:
        # Rueckfall auf die alte, grobe Regel — aber LAUT, damit niemand
        # glaubt, hier sei die Sitzung geprueft worden.
        print("WARNUNG: currentTradingPeriod/regularMarketTime fehlen, "
              "Rueckfall auf den Datumsvergleich (kann einen Tag hinterherhinken)")
        unfertig = tag(bars[-1][0]) == datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if unfertig:
        laufender_kurs = bars[-1][1]
        bars = bars[:-1]
    else:
        laufender_kurs = None
    if len(bars) < SMA_N:
        raise SystemExit("nach dem Verwerfen der laufenden Bar zu wenig Daten")

    kurs = bars[-1][1]
    sma = sum(c for _, c in bars[-SMA_N:]) / SMA_N
    stand = tag(bars[-1][0])

    # ⚠ DER VORTAG IST DIE VORLETZTE FERTIGE BAR, nicht "gestern". An einem
    # Montag liegt dazwischen das Wochenende, nach einem Feiertag zwei Tage.
    # Deshalb wird das Datum mitgeschrieben: eine Prozentzahl ohne ihren
    # Bezugspunkt ist eine Behauptung.
    vortag_kurs = bars[-2][1] if len(bars) >= 2 else None
    vortag_stand = tag(bars[-2][0]) if len(bars) >= 2 else None

    def schnitt(n):
        """SMA ueber n Bars, oder None wenn es nicht genug sind.

        ⚠ None, nicht 0 und nicht der Mittelwert ueber weniger Bars. Ein aus
        80 Kursen gerechneter 'SMA100' saehe aus wie eine Messung und waere
        keine — dieselbe Lehre wie `tech_score: 0/2`.
        """
        return (sum(c for _, c in bars[-n:]) / n) if len(bars) >= n else None

    neben = []
    for n in SMA_NEBEN:
        w = schnitt(n)
        neben.append({
            "n": n,
            "sma": round(w, 2) if w is not None else None,
            "ueber": (kurs > w) if w is not None else None,
            "abstand_pct": round((kurs / w - 1) * 100, 2) if w else None,
        })

    out = {
        "symbol": SYMBOL,
        "sma_n": SMA_N,
        "kurs": round(kurs, 2),
        "sma": round(sma, 2),
        "ueber": bool(kurs > sma),
        "abstand_pct": round((kurs / sma - 1) * 100, 2),
        "stand": stand,                       # Datum der benutzten Bar
        "geholt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bars": len(bars),
        "laufende_bar_verworfen": unfertig,
        # Gewinn/Verlust der letzten fertigen Bar gegen die davor. Waehrend
        # der Sitzung zeigt die Seite stattdessen `live.seit_schluss_pct` —
        # dieselbe Frage, nur mit dem laufenden Kurs.
        "vortag_kurs": round(vortag_kurs, 2) if vortag_kurs else None,
        "vortag_stand": vortag_stand,
        "tag_pct": (round((kurs / vortag_kurs - 1) * 100, 2)
                    if vortag_kurs else None),
        "quelle": "Yahoo Finance, Tagesschlusskurse (unbereinigt)",
        # ⚠ In einem EIGENEN Feld, nicht neben `sma` auf gleicher Hoehe. Die
        # Struktur soll schon sagen, welcher Schnitt die Regel traegt.
        "neben_smas": neben,
    }

    # ── VORLAEUFIGER STAND WAEHREND DER SITZUNG ───────────────────────────
    # ⚠ AENDERT DEN ZUSTAND NICHT. Entschieden wird aus der letzten fertigen
    # Bar; das hier ist Kontext, wie SMA50 und SMA100. Es steht in einem
    # eigenen Feld und bekommt in der Anzeige keine Ampelfarbe.
    #
    # ⚠ Gerechnet wird der Schnitt, der MORGEN dastuende, wenn heute hier
    # schliesst: die letzten 199 fertigen Schlusskurse plus der laufende.
    # Den laufenden Kurs gegen den Schnitt von gestern zu halten waere eine
    # dritte Zahl, die es nirgends gibt.
    live_px = laufender_kurs or meta.get("regularMarketPrice")
    out["live"] = None
    out["live_verlauf"] = []
    if unfertig and live_px:
        def prov_schnitt(n):
            """Der n-Tage-Schnitt, der MORGEN dastuende, wenn heute hier schliesst.

            ⚠ EINE DEFINITION FUER ALLE DREI SCHNITTE. Die Karte zeigt
            waehrend der Sitzung durchgehend den laufenden Kurs; stuende der
            SMA200 auf dem laufenden und SMA50/100 noch auf dem gestrigen
            Kurs, haette dieselbe Karte zwei Bezugspunkte.
            """
            if n < 1 or len(bars) < n - 1:
                return None
            vor = sum(c for _, c in bars[-(n - 1):]) if n > 1 else 0.0
            return (vor + float(live_px)) / n

        prov = prov_schnitt(SMA_N)
        zeit = (datetime.fromtimestamp(int(letzte_ts), timezone.utc)
                .strftime("%Y-%m-%dT%H:%M:%SZ") if letzte_ts else None)
        out["live"] = {
            "kurs": round(float(live_px), 2),
            "sma_wenn_schluss": round(prov, 2),
            "abstand_pct": round((float(live_px) / prov - 1) * 100, 2),
            "ueber": bool(float(live_px) > prov),
            "zeit": zeit,
            # Der Schlusskurs, gegen den der Zwischenstand laeuft — damit die
            # Richtung ohne zweite Quelle ablesbar ist.
            "vortag_kurs": round(kurs, 2),
            "vortag_stand": stand,
            "seit_schluss_pct": round((float(live_px) / kurs - 1) * 100, 2),
            "neben": [{
                "n": n,
                "sma": round(w, 2) if w is not None else None,
                "ueber": (float(live_px) > w) if w else None,
                "abstand_pct": (round((float(live_px) / w - 1) * 100, 2)
                                if w else None),
            } for n, w in ((n, prov_schnitt(n)) for n in SMA_NEBEN)],
        }
        # ── VERLAUF INNERHALB DES HANDELSTAGES ────────────────────────────
        # Seit dem 05.12.2026 laeuft der Workflow stuendlich: die US-Sitzung
        # dauert 6.5 Stunden, das sind sieben Punkte am Tag statt der frueheren
        # zwei. Zusammen mit dem Schlusskurs von gestern zeigen sie eine
        # RICHTUNG — und genau danach wird waehrend des Tages geschaut.
        #
        # ⚠ DER DECKEL VON 12 PUNKTEN TRAEGT DAS. Sieben Sitzungsstunden
        # passen hinein; wer den Takt noch dichter stellt (alle 30 Minuten
        # waeren 13), muss ihn mit anheben, sonst faellt der Morgen stillos
        # aus der Kurve.
        #
        # ⚠ DIE DATEI LIEST HIER IHRE EIGENE VORIGE AUSGABE. Das ist in
        # diesem Projekt schon einmal schiefgegangen (`_guard_open_orders`
        # las seine eigene Ausgabe und schuetzte dadurch nichts). Hier ist es
        # zulaessig, weil es ein ANHAENGENDES Protokoll ist und keine
        # Pruefung: faellt die alte Datei weg oder ist sie kaputt, faengt der
        # Verlauf bei null an — es geht nichts verloren ausser Punkten.
        alt = []
        try:
            with open(ZIEL, encoding="utf-8") as f:
                alt = (json.load(f) or {}).get("live_verlauf") or []
        except Exception:
            alt = []
        heute_tag = (zeit or "")[:10]
        # ⚠ Der Verlauf gehoert zum LAUFENDEN Tag, nicht zu `stand` (das ist
        # die letzte fertige Bar, also gestern). Wechselt der Tag, faengt er
        # neu an — sonst klebten Punkte von gestern an der heutigen Kurve.
        verlauf = [p for p in alt
                   if isinstance(p, dict) and str(p.get("ts", ""))[:10] == heute_tag]
        if zeit and (not verlauf or verlauf[-1].get("ts") != zeit):
            verlauf.append({"ts": zeit,
                            "kurs": round(float(live_px), 2),
                            "abstand_pct": out["live"]["abstand_pct"]})
        out["live_verlauf"] = verlauf[-12:]

    # Verlauf fuer das kleine Diagramm: je Tag Schlusskurs UND der an diesem
    # Tag gueltige Schnitt. ⚠ Der Schnitt muss MITGESCHRIEBEN werden — wer nur
    # Kurse ausliefert und im Browser den Schnitt der sichtbaren Punkte
    # rechnet, zeichnet eine andere Linie als die, ueber die entschieden wird.
    # Dieselbe Regel wie im Dashboard: das Frontend rechnet Kennzahlen nicht
    # nach, es zeigt sie.
    verlauf = []
    for k in range(max(SMA_N, len(bars) - VERLAUF_TAGE), len(bars)):
        punkt = {
            "d": tag(bars[k][0]),
            "c": round(bars[k][1], 2),
            "s": round(sum(c for _, c in bars[k - SMA_N + 1:k + 1]) / SMA_N, 2),
        }
        for n in SMA_NEBEN:
            punkt[f"s{n}"] = (round(sum(c for _, c in bars[k - n + 1:k + 1]) / n, 2)
                              if k + 1 >= n else None)
        verlauf.append(punkt)

    # ⚠ DER LAUFENDE TAG GEHOERT AN DIE KURVE, SONST ENDET SIE GESTERN.
    # Die Karte zeigt waehrend der Sitzung den laufenden Kurs; ein Diagramm,
    # das daneben bei der letzten fertigen Bar aufhoert, laesst genau die
    # Bewegung weg, wegen der man hinsieht.
    #
    # ⚠ ER WIRD MARKIERT (`vorlaeufig`), nicht stillschweigend angehaengt:
    # ein vorlaeufiger Punkt, der aussieht wie ein Schlusskurs, ist dieselbe
    # Klasse wie „PAUSCHAL 2.5 %" und `tech_score: 0/2`. Die Anzeige zeichnet
    # ihn als offenen Kreis und sagt es unter dem Diagramm.
    #
    # ⚠ Die Schnitte kommen aus DERSELBEN Quelle wie die Karte
    # (`prov_schnitt`) — zwei Rechenwege fuer denselben Punkt waeren zwei
    # Zahlen unter einer Beschriftung.
    if out["live"] and verlauf:
        lv = out["live"]
        nb = {x["n"]: x.get("sma") for x in (lv.get("neben") or [])}
        punkt = {"d": (lv.get("zeit") or "")[:10] or stand,
                 "c": lv["kurs"],
                 "s": lv["sma_wenn_schluss"],
                 "vorlaeufig": True}
        for n in SMA_NEBEN:
            punkt[f"s{n}"] = nb.get(n)
        # Ein zweiter Punkt mit demselben Datum waere ein Knick aus dem Nichts.
        if verlauf[-1]["d"] != punkt["d"]:
            verlauf.append(punkt)
    out["verlauf"] = verlauf
    # ⚠ `allow_nan=False`: ein NaN ist kein gueltiges JSON, und der Browser
    # verweigert dann die GANZE Datei. Das hat am 04.11.2026 18 MB unlesbar
    # gemacht und sah von aussen wie "es gab noch nie einen Lauf" aus.
    text = json.dumps(out, indent=1, allow_nan=False)
    with open(ZIEL, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    # ⚠ DER VERMERK WIRD GESCHRIEBEN UND DER LAUF SCHEITERT TROTZDEM. Der
    # Workflow committet die Datei und faellt danach rot aus; ein gruener Lauf
    # ueber einem gescheiterten Abruf waere die naechste Beschriftung, die
    # luegt. Deshalb `continue-on-error` am Abruf-Schritt und ein eigener
    # Schritt am Ende, der den Job scheitern laesst.
    try:
        sys.exit(main())
    except SystemExit as e:
        if not e.code:          # 0 oder None = Erfolg, unveraendert durch
            raise
        # ⚠ Auch die `raise SystemExit("...")` in main() sind Fehlschlaege
        # ("Yahoo lieferte kein Ergebnis", "zu wenig Bars") und gehoeren
        # vermerkt. Sie nur fuer Abstuerze zu schreiben hiesse, genau die
        # erwarteten Ausfaelle zu verschweigen.
        _fehlschlag(str(e.code), 1)
    except BaseException as e:
        traceback.print_exc()
        _fehlschlag(f"{type(e).__name__}: {e}", 2)
