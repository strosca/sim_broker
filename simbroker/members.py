"""Wann eine Aktie in einem der drei Leitindizes stand: Euro Stoxx 50, DAX und S&P 100.

Ohne diese Daten würde die Rückrechnung aus der heutigen Werteliste wählen, also aus Firmen, deren Aufstieg damals
niemand kannte. Darum darf ein Bot eine Aktie rückwirkend nur kaufen, solange sie in einem dieser Indizes stand. Erst
ab LISTED, dem Tag, an dem die Werteliste feststand, darf er alle Aktien der Liste kaufen.

Grenzen: Aus dem MDAX fehlen viele frühere Mitglieder, darum zählt er nicht. 15 Werte aus dem S&P 100 wie BlackRock und
AIG haben bei Yahoo keine Euro-Kurse. Engie, Dell, Arista und Sandisk kamen erst im September 2026 in einen Index und fehlen. Für ETFs gibt es keine Mitgliederlisten, ihre Auswahl stammt von 2026.

Quellen: STOXX (Datenblatt Euro Stoxx 50 April 2023, Änderungen September 2025 und 2026, DAX Juni 2026), Deutsche Börse
(DAX September 2025), Wikipedia (DAX März 2023 und September 2025, S&P 100 September 2026), S&P Dow Jones Indices (Mitteilungen
vom 01.09.2023, 01.03.2024, 07.03.2025, 05.09.2025, 06.03.2026, 23.06.2026 und 04.09.2026), dpa-AFX (Vonovia, Kering).
"""
from datetime import date

LISTED = date(2026, 12, 23).toordinal()
OPEN = date.max.toordinal()

# Mitglieder am ersten belegten Tag. Früher gilt eine Aktie als unbekannt, nicht als Mitglied.
START = {
    "Euro Stoxx 50": ("2023-04-28", "ABI.BR AD.AS ADS.DE ADYEN.AS AI.PA AIR.DE ALV.DE ASME.DE BAS.DE BAYN.DE BBVA.MC BMW.DE BN.PA BNP.PA CS.PA DB1.DE DG.PA DHL.DE DTE.DE EL.PA ENEL.MI ENI.MI "
                      "IBE.MC IFX.DE INGA.AS ISP.MI ITX.MC KER.PA MBG.DE MC.PA MUV2.DE NDA-FI.HE NOKIA.HE OR.PA PRX.AS RI.PA RMS.PA SAF.PA SAN.MC SAN.PA SAP.DE SIE.DE STLAM.MI SU.PA TTE.PA UCG.MI VNA.DE VOW3.DE"),
    "DAX": ("2023-03-20", "1COV.DE ADS.DE AIR.DE ALV.DE BAS.DE BAYN.DE BEI.DE BMW.DE BNR.DE CBK.DE CON.DE DB1.DE DBK.DE DHL.DE DTE.DE DTG.DE ENR.DE EOAN.DE FRE.DE HEI.DE HEN3.DE HNR1.DE IFX.DE MBG.DE "
            "MRK.DE MTX.DE MUV2.DE P911.DE PAH3.DE QIA.DE RHM.DE RWE.DE SAP.DE SHL.DE SIE.DE SRT3.DE SY1.DE VNA.DE VOW3.DE ZAL.DE"),
    "S&P 100": ("2023-09-18", "1YD.DE 2M6.DE 2PP.DE 3V64.DE 4AB.DE 4I1.DE 5UR.DE 6MK.DE 7DZ.DE 8GM.DE ABEA.DE ABL.DE ADB.DE AEC1.DE ALD0.DE AMD.DE AMG.DE AMZ.DE APC.DE BAC.DE BCO.DE BRM.DE BRYN.DE CAT1.DE CCC3.DE "
                "CHV.DE CIS.DE CMC.DE CPA.DE CQD.DE CSA.DE CTO.DE CTP2.DE CVS.DE DAP.DE DCO.DE DWD.DE DYH.DE FB2A.DE FMC1.DE FOO.DE FP3.DE GCP.DE GIS.DE GOS.DE HDI.DE IBM.DE INL.DE JNJ.DE KHNZ.DE KTF.DE "
                "LIN.DE LLY.DE LOM.DE M4I.DE MDO.DE MMM.DE MSF.DE NCB.DE NFC.DE NKE.DE NVD.DE NWT.DE ORC.DE PCE1.DE PEP.DE PFE.DE PHM7.DE PRG.DE QCI.DE SOBA.DE SRB.DE SWG.DE TII.DE TL0.DE TM5.DE TN8.DE "
                "TRVC.DE UNH.DE UNP.DE UPAB.DE WDP.DE WMT.DE YCP.DE"),
}
# Erster Handelstag im neuen Zustand, dazu und weg
CHANGES = {
    "Euro Stoxx 50": [("2023-09-18", "RACE.MI SGO.PA", "VNA.DE"), ("2024-01-29", "WKL.AS", ""),  # für Flutter, Tag aus dessen Abschied von der Börse Dublin geschlossen
                      ("2025-06-23", "RHM.DE", "KER.PA"), ("2025-09-22", "ARGX.BR DBK.DE ENR.DE", "NOKIA.HE RI.PA STLAM.MI"), ("2026-09-21", "NOKIA.HE", "VOW3.DE WKL.AS")],
    "DAX": [("2024-12-27", "FME.DE", "1COV.DE"), ("2025-09-22", "G1A.DE G24.DE", "P911.DE SRT3.DE"), ("2026-06-22", "HOT.DE", "PAH3.DE")],
    "S&P 100": [("2024-03-18", "ITU.DE", ""), ("2025-03-24", "PTX.DE IUI1.DE 4S0.DE", "2OY.DE KHNZ.DE FMC1.DE"), ("2025-09-22", "UT8.DE", "CQD.DE"),
                ("2026-03-23", "MTE.DE LAR0.DE AP2.DE Y5C.DE", "2PP.DE DYH.DE"), ("2026-06-30", "", "ALD0.DE"), ("2026-09-21", "5AP.DE", "NKE.DE CPA.DE")],
}


def _collect():
    out = {}
    for index, (first, syms) in START.items():
        since = dict.fromkeys(syms.split(), date.fromisoformat(first).toordinal())
        for day, new, gone in CHANGES[index]:
            day = date.fromisoformat(day).toordinal()
            for s in gone.split():
                if s in since:
                    out.setdefault(s, []).append((since.pop(s), day))
            since.update(dict.fromkeys(new.split(), day))
        for s, day in since.items():
            out.setdefault(s, []).append((day, OPEN))
    return {s: sorted(x) for s, x in out.items()}


SPANS = _collect()


def windows(sym):
    """Zeiträume [ab, bis), in denen ein Bot diese Aktie kaufen darf."""
    return SPANS.get(sym, []) + [(LISTED, OPEN)]
