"""Zusatzwerte für die Prüfung auf Survivorship-Bias: Indexmitglieder VOR Beginn des Tests, die im Universum fehlen.

Europa: Euro Stoxx 50, STOXX-Datenblatt April 2023. USA: S&P 100 Stand Ende 2024, aus dem Gedächtnis rekonstruiert (nicht amtlich belegt).
"""
ESTX = ("ASME.DE MC.PA TTE.PA SAP.DE SAN.PA SIE.DE OR.PA SU.PA ALV.DE AI.PA DTE.DE AIR.DE IBE.MC RMS.PA BNP.PA DG.PA BAYN.DE PRX.AS MBG.DE SAN.MC CS.PA ABI.BR SAF.PA EL.PA "
        "IFX.DE MUV2.DE BAS.DE ENEL.MI DHL.DE KER.PA ADYEN.AS INGA.AS ISP.MI STLAM.MI BBVA.MC DB1.DE UCG.MI ITX.MC BMW.DE ENI.MI VOW3.DE ADS.DE NOKIA.HE VNA.DE "
        "RI.PA BN.PA AD.AS NDA-FI.HE").split()  # CRH und Flutter sind an die NYSE gewechselt, ohne Euro-Kurs
SP100_IN = ("APC.DE 4AB.DE ABL.DE ADB.DE AMD.DE AMG.DE AMZ.DE 1YD.DE AEC1.DE BCO.DE NCB.DE PCE1.DE BRYN.DE TRVC.DE CAT1.DE CTP2.DE YCP.DE CTO.DE FOO.DE CIS.DE CHV.DE DCO.DE WDP.DE "
            "FMC1.DE GCP.DE GIS.DE 8GM.DE ABEA.DE GOS.DE HDI.DE ALD0.DE IBM.DE INL.DE ITU.DE IUI1.DE JNJ.DE CMC.DE CCC3.DE LIN.DE LLY.DE LOM.DE M4I.DE MDO.DE FB2A.DE PHM7.DE 6MK.DE DWD.DE "
            "MSF.DE FP3.DE NFC.DE NKE.DE NVD.DE ORC.DE PEP.DE PFE.DE PRG.DE 4I1.DE 2PP.DE QCI.DE 5UR.DE SRB.DE SOBA.DE TN8.DE TM5.DE TL0.DE TII.DE UNH.DE UPAB.DE 3V64.DE BAC.DE NWT.DE WMT.DE 7DZ.DE").split()
EXTRA = {"RI.PA": ("Pernod Ricard", "RI.PA"), "BN.PA": ("Danone", "BN.PA"), "AD.AS": ("Ahold Delhaize", "AD.AS"), "NDA-FI.HE": ("Nordea", "NDA-FI.HE"),
         "CSA.DE": ("Accenture", "ACN"), "AINN.DE": ("AIG", "AIG"), "A0T.DE": ("American Tower", "AMT"), "BN9.DE": ("Bank of New York", "BK"), "BLQA.DE": ("BlackRock", "BLK"),
         "BRM.DE": ("Bristol", "BMY"), "CQD.DE": ("Charter", "CHTR"), "CPA.DE": ("Colgate", "CL"), "CFX.DE": ("Capital One", "COF"), "CVS.DE": ("CVS", "CVS"), "DAP.DE": ("Danaher", "DHR"),
         "2OY.DE": ("Dow", "DOW"), "D2MN.DE": ("Duke", "DUK"), "EMR.DE": ("Emerson", "EMR"), "FDX.DE": ("FedEx", "FDX"), "GDX.DE": ("General Dynamics", "GD"), "KHNZ.DE": ("Kraft Heinz", "KHC"),
         "LWE.DE": ("Lowe", "LOW"), "KTF.DE": ("Mondelez", "MDLZ"), "2M6.DE": ("Medtronic", "MDT"), "MWZ.DE": ("MetLife", "MET"), "MMM.DE": ("3M", "MMM"), "SWG.DE": ("Schwab", "SCHW"),
         "SOT.DE": ("Southern", "SO"), "SQI.DE": ("Simon", "SPG"), "DYH.DE": ("Target", "TGT"), "UNP.DE": ("Union Pacific", "UNP"), "UB5.DE": ("Bancorp", "USB")}

if __name__ == "__main__":
    from simbroker import market  # noqa: F401
