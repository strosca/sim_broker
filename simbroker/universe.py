"""Handelbare Werte. Alle Kurse in Euro (Xetra), passend zu Trade Republic.

Felder: Yahoo-Ticker, Name, Art, halber Spread in Basispunkten.
Arten: stock (Aktie), etf (Aktien-ETF), safe (Gold, Anleihen, Geldmarkt).
"""

UNIVERSE = [
    # Deutschland und Europa
    ("SAP.DE", "SAP", "stock", 4), ("SIE.DE", "Siemens", "stock", 4),
    ("ALV.DE", "Allianz", "stock", 4), ("DTE.DE", "Deutsche Telekom", "stock", 4),
    ("AIR.DE", "Airbus", "stock", 5), ("MUV2.DE", "Münchener Rück", "stock", 5),
    ("RHM.DE", "Rheinmetall", "stock", 6), ("ENR.DE", "Siemens Energy", "stock", 6),
    ("IFX.DE", "Infineon", "stock", 5), ("DBK.DE", "Deutsche Bank", "stock", 5),
    ("CBK.DE", "Commerzbank", "stock", 6), ("BAS.DE", "BASF", "stock", 5),
    ("BMW.DE", "BMW", "stock", 5), ("MBG.DE", "Mercedes-Benz", "stock", 5),
    ("VOW3.DE", "Volkswagen Vz.", "stock", 5), ("ADS.DE", "Adidas", "stock", 5),
    ("DHL.DE", "DHL Group", "stock", 5), ("EOAN.DE", "E.ON", "stock", 5),
    ("RWE.DE", "RWE", "stock", 5), ("DB1.DE", "Deutsche Börse", "stock", 5),
    ("MTX.DE", "MTU Aero Engines", "stock", 7), ("ASME.DE", "ASML", "stock", 7),
    # USA
    ("APC.DE", "Apple", "stock", 7), ("MSF.DE", "Microsoft", "stock", 7),
    ("NVD.DE", "NVIDIA", "stock", 7), ("AMZ.DE", "Amazon", "stock", 7),
    ("ABEA.DE", "Alphabet A", "stock", 7), ("FB2A.DE", "Meta", "stock", 8),
    ("TL0.DE", "Tesla", "stock", 8), ("AMD.DE", "AMD", "stock", 9),
    ("1YD.DE", "Broadcom", "stock", 9), ("PTX.DE", "Palantir", "stock", 10),
    ("NFC.DE", "Netflix", "stock", 10), ("BRYN.DE", "Berkshire Hathaway B", "stock", 8),
    ("CMC.DE", "JPMorgan Chase", "stock", 10), ("3V64.DE", "Visa", "stock", 10),
    ("LLY.DE", "Eli Lilly", "stock", 10), ("CCC3.DE", "Coca-Cola", "stock", 10),
    # Aktien-ETFs
    ("EUNL.DE", "MSCI World ETF", "etf", 2), ("SXR8.DE", "S&P 500 ETF", "etf", 2),
    ("SXRV.DE", "Nasdaq 100 ETF", "etf", 3), ("EXS1.DE", "DAX ETF", "etf", 2),
    ("EXSA.DE", "STOXX Europe 600 ETF", "etf", 3), ("IS3N.DE", "Emerging Markets ETF", "etf", 4),
    ("IUSN.DE", "World Small Cap ETF", "etf", 5), ("QDVE.DE", "US-Technologie ETF", "etf", 4),
    ("VVSM.DE", "Halbleiter ETF", "etf", 6), ("DFEN.DE", "Verteidigung ETF", "etf", 7),
    # Sichere Häfen
    ("4GLD.DE", "Xetra-Gold", "safe", 4), ("EUNH.DE", "Euro-Staatsanleihen ETF", "safe", 4),
    ("XEON.DE", "Euro-Geldmarkt ETF", "safe", 1),
]

BENCHMARK = "EUNL.DE"
BUDGETS = [1000, 2000, 3000, 5000, 7500, 10000, 15000, 20000, 30000, 50000]
