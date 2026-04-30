"""
EUR-Lex Sector 3 RAG Testing Script
Sends 150 expert-level legal queries to test RAG system capabilities.

Test Categories:
1. Annex Blindness (Q1-50): Precision retrieval from nested tables, cross-referenced annexes
2. Short Contexts (Q51-100): Conversational memory with ambiguous pronouns and implicit references  
3. Multiquery (Q101-150): Complex compound queries requiring multi-source synthesis
"""

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
import httpx

# Configuration
API_URL = "http://localhost:8000/search"
OUTPUT_DIR = Path("test_suite_C_results")
TIMEOUT = 1500  # 25 minutes per query

# Create output directory
OUTPUT_DIR.mkdir(exist_ok=True)

# 150 Test Questions - EUR-Lex Sector 3 (Legal Acts)
TEST_QUESTIONS = [
    # ==================================================================================
    # PART 1: ANNEX BLINDNESS (Questions 1-50)
    # Test Objective: Precision retrieval from deeply nested tables, cross-referenced 
    # annexes, conditional values, and edge-case parameters.
    # ==================================================================================
    
    # Q1
    "Regulation (EU) 2023/956 (CBAM): In Annex III, what is the precise default value for indirect emissions (in tCO₂e/MWh) when determining embedded emissions for goods produced using electricity from an unknown source?",
    
    # Q2
    "Regulation (EC) No 1907/2006 (REACH): In Annex XVII, Entry 28, what is the specific derogation condition that permits the use of nickel in piercing post assemblies?",
    
    # Q3
    "Directive 2006/112/EC (VAT): Cross-referencing Annex III Category 10 with Article 98, what is the precise scope of the reduced rate for 'renovation and repairing of private dwellings'—does it include labour only, materials only, or both?",
    
    # Q4
    "Regulation (EU) 2024/1689 (AI Act): In Annex III, Point 6(b), regarding AI systems for credit scoring of natural persons, what is the specific threshold criterion that excludes fraud detection systems from high-risk classification?",
    
    # Q5
    "Regulation (EU) No 1169/2011 (Food Information): In Annex VII, Part B, what is the specific designation required when 'mechanically separated meat' is used as an ingredient, and what minimum font size applies per Annex IV?",
    
    # Q6
    "Regulation (EU) 2020/852 (Taxonomy): In Annex I, Section 4.1 (Electricity generation using solar photovoltaic technology), what is the lifecycle GHG emissions threshold (g CO₂e/kWh) for substantial contribution to climate change mitigation?",
    
    # Q7
    "Regulation (EC) No 1272/2008 (CLP): In Annex VI, Table 3.1, for the entry 'Arsenic acid and its salts,' what is the specific concentration limit (SCL) that triggers the classification Carc. 1A?",
    
    # Q8
    "Regulation (EU) 2017/745 (MDR): Cross-referencing Annex VIII (Rule 13) with Annex IX (Section 5.2), for a Class IIb active device intended for diagnosis, what is the minimum clinical evidence threshold in terms of equivalence demonstration?",
    
    # Q9
    "Directive 2010/75/EU (Industrial Emissions): In Annex V, Part 2, Table 1, for a co-incineration plant using hazardous waste as fuel where waste constitutes >40% of heat release, what is the interpolation formula for the SO₂ limit?",
    
    # Q10
    "Regulation (EU) No 575/2013 (CRR): In Annex I, for 'Undrawn credit facilities which may be cancelled unconditionally at any time,' what Credit Conversion Factor (CCF) applies, and does this change under the Standardised Approach versus IRB?",
    
    # Q11
    "Regulation (EU) 2019/1009 (Fertilising Products): In Annex I, PFC 1(B)(I), for a 'solid organo-mineral fertiliser,' what are the combined minimum nutrient content requirements (N+P₂O₅+K₂O) and maximum C/N ratio?",
    
    # Q12
    "Directive 2008/50/EC (Air Quality): In Annex XIV, Section B, what is the exact formula for the 'Average Exposure Indicator' (AEI) for PM₂.₅, and which urban background sampling points must be included?",
    
    # Q13
    "Regulation (EU) No 517/2014 (F-Gases): In Annex V, what is the phase-down percentage (as a fraction of the baseline) for hydrofluorocarbons placed on the market during the period 2027-2029?",
    
    # Q14
    "Regulation (EC) No 1333/2008 (Food Additives): In Annex II, Part E, Category 01.7.5 (Processed cheese), what is the quantum satis status of E 339 (Sodium phosphates) versus the specific MPL for E 452 (Polyphosphates)?",
    
    # Q15
    "Regulation (EU) 2018/858 (Motor Vehicle Approval): In Annex II, Appendix 2, what is the specific multi-stage type-approval coding sequence for a 'Special purpose vehicle—Mobile crane' (Category N₃)?",
    
    # Q16
    "Directive 2012/19/EU (WEEE): In Annex VII, what is the minimum recovery rate (%) for Category 4 equipment, and how does this differ from the recycling rate for the same category?",
    
    # Q17
    "Regulation (EU) 2016/425 (PPE): In Annex II, Section 3.10.2, what is the specific impact resistance requirement (in Joules) for PPE protecting against projectiles (Category III)?",
    
    # Q18
    "Regulation (EU) No 910/2014 (eIDAS): In Annex IV, Point (c), what additional requirements apply to qualified certificates for electronic seals that do not apply to electronic signatures per Annex I?",
    
    # Q19
    "Directive 2009/48/EC (Toy Safety): In Annex II, Part III, Table 2, what is the specific migration limit for Chromium (VI) in 'dry, brittle, powder-like or pliable toy material,' and how does this compare to 'scraped-off toy material'?",
    
    # Q20
    "Regulation (EU) 2021/2115 (CAP Strategic Plans): In Annex I, what is the difference between Output Indicator O.14 ('Number of hectares benefiting from support for organic farming') and Result Indicator R.29?",
    
    # Q21
    "Directive 2003/87/EC (ETS): In Annex IV, Part B, for a 'Combustion installation' calculating its annual emissions, what is the specific Tier 2a requirement for the uncertainty threshold of fuel flow measurements?",
    
    # Q22
    "Regulation (EU) 2015/757 (MRV Shipping): In Annex II, Part A, for the voyage data monitoring plan, what specific information regarding 'cargo carried' must be recorded for bulk carriers versus container ships?",
    
    # Q23
    "Regulation (EC) No 1223/2009 (Cosmetics): In Annex V, Entry 22, what is the maximum concentration of Hydrogen peroxide permitted in 'oral hygiene products' versus 'skin products'?",
    
    # Q24
    "Directive 2000/14/EC (Noise Emission): In Annex III, Part A, for 'Concrete-breakers and picks, hand-held,' what is the permitted sound power level formula as a function of mass (m in kg)?",
    
    # Q25
    "Regulation (EU) No 528/2012 (Biocidal Products): In Annex I, what is the specific renewal period for inclusion of an 'active substance' in the Union list of approved active substances?",
    
    # Q26
    "Directive 2014/40/EU (Tobacco Products): In Annex II, Section 2, what is the measurement tolerance permitted for Tar when verifying compliance with the 10mg limit per cigarette?",
    
    # Q27
    "Regulation (EU) 2021/782 (Rail Passengers): Cross-referencing Annex I (CIV) Article 32 with the Regulation's Article 18, what is the compensation formula for delays exceeding 120 minutes for long-distance services?",
    
    # Q28
    "Directive 2002/49/EC (Environmental Noise): In Annex II, Point 3, what specific assessment method is permitted for 'industrial noise' when the interim methods prove inadequate?",
    
    # Q29
    "Regulation (EU) No 600/2014 (MiFIR): In Annex I, Table 1, for 'shares traded on a trading venue' with average daily turnover (ADT) between €1 million and €5 million, what is the minimum size of orders qualifying for the large-in-scale waiver?",
    
    # Q30
    "Regulation (EU) 2016/1628 (NRMM): In Annex II, Table II-1, for a Stage V engine in subcategory NRE-v-5, what are the combined limits for HC+NOₓ (g/kWh) and PM (g/kWh)?",
    
    # Q31
    "Directive 2004/37/EC (Carcinogens): In Annex III, what is the 'transitional' limit value for 'respirable crystalline silica dust' applicable until 2027, versus the standard limit?",
    
    # Q32
    "Regulation (EU) 2019/2088 (SFDR): In Annex I of the RTS, Table 1, what is the mandatory Principal Adverse Impact indicator #4 regarding 'exposure to companies active in the fossil fuel sector'?",
    
    # Q33
    "Regulation (EU) 2023/1542 (Batteries): In Annex XIII, Part B, what is the minimum collection rate for waste portable batteries by 31 December 2027, and how is the 'placing on the market' baseline calculated?",
    
    # Q34
    "Directive 2012/27/EU (Energy Efficiency): In Annex VII, Point 2.1, what is the maximum permissible primary energy factor (PEF) for electricity to be used in savings calculations?",
    
    # Q35
    "Regulation (EC) No 1005/2009 (Ozone): In Annex II, Group VIII, what is the Ozone Depleting Potential (ODP) of 'Bromochloromethane' and what is its phase-out status?",
    
    # Q36
    "Directive 2013/34/EU (Accounting): In Annex IV, for 'Large undertakings and public-interest entities,' what additional line items are required in the profit and loss account compared to Annex V (small)?",
    
    # Q37
    "Regulation (EU) 2016/792 (HICP): In Annex II, what is the weighting coefficient methodology for 'owner-occupied housing' and is this component currently included in the headline HICP?",
    
    # Q38
    "Directive 92/83/EEC (Alcohol Excise): In Annex II, what is the minimum actual alcoholic strength by volume for products classified as 'other fermented beverages' to qualify for reduced rates applicable to 'small independent producers'?",
    
    # Q39
    "Regulation (EU) No 1308/2013 (CMO): In Annex VIII, Part I, Section B, what is the maximum total sulphur dioxide content (mg/l) for 'red wine' with a residual sugar content exceeding 5 g/l?",
    
    # Q40
    "Regulation (EU) 2023/1115 (Deforestation-free products): In Annex II, what are the specific Combined Nomenclature codes for 'printed matter' that falls within the scope regarding paper-based products?",
    
    # Q41
    "Regulation (EU) No 648/2012 (EMIR): In Annex I, Table 2, for 'Interest rate derivatives,' what is the specific minimum remaining maturity threshold that triggers the initial margin requirement?",
    
    # Q42
    "Directive 2011/65/EU (RoHS): In Annex III, Exemption 6(c), what is the permitted concentration of lead in 'copper alloys containing up to 4% lead by weight'?",
    
    # Q43
    "Regulation (EU) 2018/1139 (EASA): In Annex IV (Part-CAT), Section 2, what are the specific fuel reserve requirements for 'IFR flights' to an aerodrome with no available alternate?",
    
    # Q44
    "Regulation (EU) 2019/943 (Electricity): In Annex III, what is the threshold (hours per year) of expected scarcity below which a capacity mechanism may not be introduced?",
    
    # Q45
    "Directive (EU) 2018/2001 (RED II): In Annex IX, Part A, what specific feedstocks are listed under Point (p) regarding 'biomass fraction of wastes'?",
    
    # Q46
    "Regulation (EC) No 1831/2003 (Feed Additives): In Annex III, what is the 'withdrawal period' requirement for coccidiostats and histomonostats before slaughter?",
    
    # Q47
    "Directive 98/70/EC (Fuel Quality): In Annex II, what is the minimum cetane number required for diesel fuel marketed in the EU?",
    
    # Q48
    "Regulation (EU) 2015/2283 (Novel Foods): In Annex III, Part C, what 'traditional foods from third countries' notification procedure applies, and what is the specific timeline for EFSA objections?",
    
    # Q49
    "Regulation (EU) 2022/2560 (Foreign Subsidies): In Annex II, what are the specific indicators for assessing 'distortive subsidies' in the context of public procurement?",
    
    # Q50
    "Directive 2014/90/EU (Marine Equipment): In Annex II, Module G (Unit verification), what is the permitted alternative when a full Module B + D assessment is not feasible for bespoke equipment?",

    # ==================================================================================
    # PART 2: SHORT CONTEXTS - CONVERSATIONAL MEMORY (Questions 51-100)
    # Test Objective: The AI must resolve ambiguous pronouns, elliptical references, and
    # implicit context from Turn 1. Turn 2 deliberately uses vague language forcing the
    # system to maintain coherent understanding.
    # ==================================================================================
    
    # Q51
    "[CONTEXT: Our client manufactures generative AI systems trained on text and code—definitely caught by the AI Act.] QUESTION: Does it require a fundamental rights impact assessment before deployment?",
    
    # Q52
    "[CONTEXT: We're advising a fintech that operates as a 'payment initiation service provider' under PSD2.] QUESTION: What's the capital requirement?",
    
    # Q53
    "[CONTEXT: The substance we're dealing with is listed in Annex XIV of REACH.] QUESTION: Can we still use it after the sunset date if our application is pending?",
    
    # Q54
    "[CONTEXT: My client is a 'Very Large Online Platform' under the DSA.] QUESTION: How often do they need to do the assessment?",
    
    # Q55
    "[CONTEXT: We're looking at a cross-border merger where the acquiring company is German and target is French.] QUESTION: Which law governs employee participation rights?",
    
    # Q56
    "[CONTEXT: The device is implantable and Class III under the MDR.] QUESTION: Do they need the clinical investigation, or can they rely on equivalence?",
    
    # Q57
    "[CONTEXT: Our client has been designated as a 'gatekeeper' for their messaging service.] QUESTION: What's the interoperability deadline?",
    
    # Q58
    "[CONTEXT: The worker was posted from Poland to Belgium for 9 months already.] QUESTION: If it goes beyond 12, what changes?",
    
    # Q59
    "[CONTEXT: We're processing biometric data for a workplace access control system.] QUESTION: Is consent the only legal basis, or can we use something else?",
    
    # Q60
    "[CONTEXT: The insurer is calculating its SCR using the standard formula under Solvency II.] QUESTION: Can they use undertaking-specific parameters for that module?",
    
    # # Q61
    # "[CONTEXT: This is a Seveso upper-tier establishment handling LPG.] QUESTION: What's the domino effect consultation radius?",
    
    # # Q62
    # "[CONTEXT: Our benchmark is designated as 'critical' under the Benchmark Regulation.] QUESTION: Can the administrator be compelled to continue providing it?",
    
    # # Q63
    # "[CONTEXT: The fund is classified as an Article 9 product under SFDR.] QUESTION: Does that mean they have to report on all the PAI indicators?",
    
    # # Q64
    # "[CONTEXT: We're exporting dual-use software with encryption capabilities.] QUESTION: If the end-user is a university in Singapore, do we still need the licence?",
    
    # # Q65
    # "[CONTEXT: The concentration exceeds the Community dimension thresholds.] QUESTION: What's the deadline for notification—is it from signing or closing?",
    
    # # Q66
    # "[CONTEXT: My client is an 'online marketplace' as defined under the General Product Safety Regulation.] QUESTION: If they discover a dangerous product, how quickly do they need to inform the authorities?",
    
    # # Q67
    # "[CONTEXT: The asset-referenced token we're advising on has a float exceeding €5 billion.] QUESTION: Does that trigger the 'significant' classification automatically?",
    
    # # Q68
    # "[CONTEXT: We're dealing with orphan works held by a cultural heritage institution.] QUESTION: Can they monetise reproductions, or only use them non-commercially?",
    
    # # Q69
    # "[CONTEXT: The trademark application was filed for a colour per se—specifically Pantone 2685 C.] QUESTION: What's the acquired distinctiveness threshold?",
    
    # # Q70
    # "[CONTEXT: The data subject exercised their right to erasure against our client.] QUESTION: If there's pending litigation, does that change the analysis?",
    
    # # Q71
    # "[CONTEXT: Our client entered into a distance contract for a financial service.] QUESTION: Is the withdrawal period 14 days or 30?",
    
    # # Q72
    # "[CONTEXT: The whistleblower first reported internally but received no response for three months.] QUESTION: Are they now protected if they go to the press?",
    
    # # Q73
    # "[CONTEXT: We're importing iron and steel products covered by CBAM.] QUESTION: What information does the declaration need to contain about embedded emissions?",
    
    # # Q74
    # "[CONTEXT: The consumer purchased a smart TV with embedded software.] QUESTION: Which directive governs the conformity—the goods one or the digital content one?",
    
    # # Q75
    # "[CONTEXT: The clinical trial involves a vulnerable population—specifically patients in emergency situations.] QUESTION: Can we proceed without prior informed consent?",
    
    # # Q76
    # "[CONTEXT: The company qualifies as a 'large undertaking' under the CSRD.] QUESTION: When do they have to start reporting—is it FY 2024 or 2025?",
    
    # # Q77
    # "[CONTEXT: We're advising on a 'sub-threshold' AIFM managing a fund of €90 million.] QUESTION: Do they still need to register, even if they don't need full authorisation?",
    
    # # Q78
    # "[CONTEXT: The product is a plant protection product containing a candidate for substitution.] QUESTION: Does that affect the authorisation period?",
    
    # # Q79
    # "[CONTEXT: The ship is flagged to Malta and will be recycled at a facility in Turkey.] QUESTION: Is that facility even permitted under the regulation?",
    
    # # Q80
    # "[CONTEXT: The contract is governed by French law, but performance is entirely in Germany.] QUESTION: Does that affect the applicable mandatory rules?",
    
    # # Q81
    # "[CONTEXT: The consumer bought a defective product that caused property damage.] QUESTION: Is there a threshold for the damage before liability applies?",
    
    # # Q82
    # "[CONTEXT: We're setting up an ELTIF targeting retail investors.] QUESTION: What's the minimum holding period they need to be warned about?",
    
    # # Q83
    # "[CONTEXT: The installation exceeded its free allocation of allowances by 15%.] QUESTION: What's the penalty per excess tonne?",
    
    # # Q84
    # "[CONTEXT: The AI system is used for CV-screening in recruitment.] QUESTION: Is human oversight mandatory, or can it be fully automated?",
    
    # # Q85
    # "[CONTEXT: We notified the concentration and the Commission opened Phase II.] QUESTION: How long do we have before a decision, assuming no stop-the-clock?",
    
    # # Q86
    # "[CONTEXT: The platform allows user-generated content but doesn't actively curate it.] QUESTION: Can they still benefit from the hosting exemption?",
    
    # # Q87
    # "[CONTEXT: The packaging is plastic and contains recycled content.] QUESTION: What's the minimum recycled content percentage by 2030?",
    
    # # Q88
    # "[CONTEXT: The UCITS fund wants to invest in crypto-asset derivatives.] QUESTION: Is that permitted under the eligible assets rules?",
    
    # # Q89
    # "[CONTEXT: The flight was delayed by 4 hours but they provided meals and refreshments.] QUESTION: Is compensation still payable, or just care?",
    
    # # Q90
    # "[CONTEXT: We're transferring personal data to India for processing.] QUESTION: Without an adequacy decision, what's the fastest lawful mechanism?",
    
    # # Q91
    # "[CONTEXT: The machinery has 'partly completed machinery' status.] QUESTION: Does it still need the declaration of incorporation?",
    
    # # Q92
    # "[CONTEXT: The credit agreement is for €35,000 for home renovation.] QUESTION: Is it caught by the Consumer Credit Directive or the Mortgage Credit one?",
    
    # # Q93
    # "[CONTEXT: The temporary agency worker has been on assignment for 18 months.] QUESTION: Are there any rules limiting assignment duration?",
    
    # # Q94
    # "[CONTEXT: We're building a crowdfunding platform for non-transferable securities.] QUESTION: What's the maximum someone can invest in a single project?",
    
    # # Q95
    # "[CONTEXT: The trademark was registered in the EU but hasn't been used in 5 years.] QUESTION: Can it be revoked, or is there a grace period?",
    
    # # Q96
    # "[CONTEXT: The defendant is domiciled in France but the tort occurred in Spain.] QUESTION: Can the claimant choose where to sue?",
    
    # # Q97
    # "[CONTEXT: We're a hosting provider and received a notice about terrorist content.] QUESTION: What's the removal deadline if it's a cross-border order?",
    
    # # Q98
    # "[CONTEXT: The insured event occurred before Brexit but the claim was filed after.] QUESTION: Which regulatory regime applies to the solvency assessment?",
    
    # # Q99
    # "[CONTEXT: The settlement system was designated under the Settlement Finality Directive.] QUESTION: From what moment are transfer orders irrevocable?",
    
    # # Q100
    # "[CONTEXT: The railway undertaking is operating a cross-border passenger service.] QUESTION: Which body is competent for the safety certificate—national or ERA?",

    # ==================================================================================
    # PART 3: MULTIQUERY - COMPLEX COMPOUND QUERIES (Questions 101-150)
    # Test Objective: Each prompt requires retrieving and synthesising information from
    # multiple distinct provisions, often across different regulations or requiring
    # conditional logic.
    # ==================================================================================
    
    # Q101
    "Under GDPR Article 83(5), what is the maximum administrative fine for violating the principles of lawful processing (Article 6), AND under Article 83(4), how does this differ from fines for violating obligations of the controller regarding data protection by design?",
    
    # Q102
    "Comparing the AI Act with MDR 2017/745: If an AI system is embedded in a Class IIa medical device, which conformity assessment procedure applies—the AI Act's requirements or the MDR's notified body procedure, and is there an express coordination mechanism?",
    
    # Q103
    "Under the Brussels I Recast (1215/2012), what is the jurisdictional rule for contracts concluded by consumers (Article 17-19), AND how does the recent CJEU case law interpret 'directing activities' for e-commerce platforms that passively accept orders from EU consumers?",
    
    # Q104
    "Explain the interaction between Directive 2019/790 (Copyright) Article 17(4) on content-sharing platforms' liability AND the DSA (2022/2065) Article 6 hosting exemption—does the DSA apply to Article 17 situations?",
    
    # Q105
    "Under MiCA (2023/1114), what is the definition of 'electronic money token' (Article 3), AND how do the reserve requirements for such tokens differ from those for 'asset-referenced tokens' under Article 36?",
    
    # Q106
    "Comparing Rome I (593/2008) and Rome II (864/2007): For a product liability claim arising from a defective product purchased online, how is the applicable law determined for the contract versus the tort claim if the consumer's habitual residence differs from the place of damage?",
    
    # Q107
    "Under the SFDR (2019/2088), what are the disclosure requirements for 'Article 8 products' versus 'Article 9 products,' AND how do these interact with the Taxonomy Regulation's minimum investment thresholds for 'environmentally sustainable investments'?",
    
    # Q108
    "What is the relationship between the ePrivacy Directive (2002/58/EC) requirements for cookie consent AND the GDPR's valid consent standard—specifically, does silence or pre-ticked boxes satisfy either regime, and what did the Planet49 judgment clarify?",
    
    # Q109
    "Under Directive 2014/104/EU (Antitrust Damages), what is the rebuttable presumption regarding cartel harm (Article 17), AND how does this interact with the 'passing-on' defence (Article 13)—can both be invoked simultaneously by the defendant?",
    
    # Q110
    "Comparing CRD IV (2013/36/EU) and CRR (575/2013): What is the difference between the 'capital conservation buffer' and the 'systemic risk buffer,' and under what circumstances can both be applied cumulatively to the same institution?",
    
    # Q111
    "Under the DSA (2022/2065), what constitutes a 'Very Large Online Search Engine' (Article 33), AND what specific algorithmic transparency obligations apply to such entities under Article 27 that do not apply to regular online platforms?",
    
    # Q112
    "How does the Posted Workers Directive (96/71/EC) as amended by (EU) 2018/957 interact with Regulation 883/2004 on social security coordination—specifically, can a worker be subject to host-state employment terms while remaining affiliated to home-state social security?",
    
    # Q113
    "Under the Prospectus Regulation (2017/1129), what triggers the obligation to publish a prospectus supplement (Article 23), AND how does this interact with the 'withdrawal right' of investors who have already agreed to purchase securities?",
    
    # Q114
    "Comparing BRRD (2014/59/EU) and the DGSD (2014/49/EU): If a bank enters resolution and the bail-in tool is applied, which claims are protected by the deposit guarantee scheme, and what is the 'creditor hierarchy' determining who absorbs losses first?",
    
    # Q115
    "Under Regulation 261/2004 (Air Passenger Rights), what are the conditions for the 'extraordinary circumstances' defence (Article 5(3)), AND how did the Sturgeon judgment modify the original regulation regarding compensation for long delays?",
    
    # Q116
    "How does the Data Governance Act (2022/868) concept of 'data intermediation services' (Article 10) interact with the GDPR's rules on controllers and processors—specifically, is a data intermediary a processor, joint controller, or a separate category?",
    
    # Q117
    "Under the EMIR Refit (2019/834) amendments to EMIR (648/2012), which categories of counterparties are subject to the clearing obligation, AND how does the 'small financial counterparty' exemption interact with the calculation of aggregate month-end positions?",
    
    # Q118
    "Comparing Directive 2011/83/EU (Consumer Rights) and Directive (EU) 2019/770 (Digital Content): If a consumer purchases a subscription to a streaming service, which directive governs the withdrawal right, and does the commencement of performance before the withdrawal period expires affect the right?",
    
    # Q119
    "Under the Taxonomy Regulation (2020/852), what are the 'minimum safeguards' required for an activity to be taxonomy-aligned (Article 18), AND how do these interact with the due diligence requirements under the Corporate Sustainability Due Diligence Directive (2024/1760)?",
    
    # Q120
    "How does the Network and Information Security Directive (NIS2) (2022/2555) interact with Regulation (EU) 2019/881 (Cybersecurity Act)—specifically, for an entity in both an 'essential' sector and subject to a sectoral certification scheme, which requirements take precedence?",
    
    # Q121
    "Under the General Product Safety Regulation (2023/988), what are the specific obligations of 'fulfilment service providers' (Article 22), AND how do these differ from the obligations of 'online marketplaces' (Article 22)?",
    
    # Q122
    "Comparing Solvency II (2009/138/EC) and the IDD (2016/97): For an insurance undertaking distributing its own products directly to consumers, which product oversight and governance (POG) requirements apply, and is there overlap or hierarchy?",
    
    # Q123
    "Under the AI Act (2024/1689), what are the requirements for 'foundation models' under the 'general purpose AI' provisions, AND how do the tiered obligations differ based on whether the model presents 'systemic risk'?",
    
    # Q124
    "How does the Collective Redress Directive (2020/1828) interact with Regulation 1215/2012 (Brussels I Recast)—specifically, which Member State has jurisdiction for a representative action brought by a qualified entity established in one Member State against a defendant domiciled in another?",
    
    # Q125
    "Under the CSRD (2022/2464) amendments to Directive 2013/34/EU, what is the definition of 'value chain' for sustainability reporting purposes, AND how do the limitations on value chain reporting for SMEs interact with the reporting obligations of their large-undertaking customers?",
    
    # Q126
    "Comparing MiFID II (2014/65/EU) and the IFR/IFD (2019/2033 & 2034): For an investment firm that qualifies as a 'Class 2' firm, what are the capital requirements, and how do these differ from a 'Class 3' firm?",
    
    # Q127
    "Under the DMA (2022/1925), what is the specific obligation regarding 'data portability' for messaging services (Article 6(9)), AND how does this interact with the interoperability obligations under Article 7 for number-independent interpersonal communication services?",
    
    # Q128
    "How does the Whistleblowing Directive (2019/1937) interact with GDPR data protection rights—specifically, if a whistleblower report contains personal data about the person implicated, what are their data subject rights regarding access and erasure?",
    
    # Q129
    "Under the Consumer Credit Directive (2008/48/EC), what is the formula for calculating the Annual Percentage Rate of Charge (APRC), AND how does this differ from the 'total cost of credit' calculation under the Mortgage Credit Directive (2014/17/EU)?",
    
    # Q130
    "Comparing Regulation (EU) 2019/1150 (P2B) and the DSA (2022/2065): For an online platform that is both a 'gatekeeper' under the DMA and a 'VLOP' under the DSA, do the transparency obligations regarding ranking parameters under each regulation differ, and which takes precedence?",
    
    # Q131
    "Under the Ship Recycling Regulation (1257/2013), what are the requirements for the 'Inventory of Hazardous Materials' (IHM), AND how does the 'European List of ship recycling facilities' (Article 16) interact with the Basel Convention for ships destined for non-EU facilities?",
    
    # Q132
    "How does the Batteries Regulation (2023/1542) concept of 'due diligence' (Article 48) interact with the Deforestation Regulation (2023/1115)—specifically, if a battery manufacturer sources cobalt from a region affected by both regulations, are the due diligence obligations cumulative or substitutive?",
    
    # Q133
    "Under the Unfair Commercial Practices Directive (2005/29/EC), what is the distinction between the 'average consumer' test and the 'vulnerable consumer' test, AND how does the 'blacklist' in Annex I interact with these tests—are blacklisted practices per se unfair regardless of consumer impact?",
    
    # Q134
    "Comparing Directive 2001/29/EC (InfoSoc) and Directive 2019/790 (DSM): What are the conditions for the 'parody' exception, AND did the DSM Directive modify or harmonise Member State implementation of this exception?",
    
    # Q135
    "Under the AIFMD (2011/61/EU) as amended by AIFMD II (2024/927), what are the new requirements for 'loan-originating AIFs,' AND how do the leverage limits for such funds interact with the general leverage reporting requirements under Article 24?",
    
    # Q136
    "How does the Trade Secrets Directive (2016/943) interact with the Whistleblowing Directive (2019/1937)—specifically, if a whistleblower discloses trade secrets in their report, are they protected from liability under both regimes?",
    
    # Q137
    "Under Regulation (EU) No 596/2014 (MAR), what is the definition of 'inside information' (Article 7), AND how does the 'legitimate interests' exemption for delayed disclosure (Article 17(4)) interact with the issuer's obligation not to mislead the market?",
    
    # Q138
    "Comparing the General Data Protection Regulation (2016/679) and the eIDAS Regulation (910/2014): For a qualified trust service provider issuing qualified certificates, what are the data protection obligations regarding certificate information that is publicly available in the trusted list?",
    
    # Q139
    "Under the Supply Chain Due Diligence Directive (2024/1760), what is the definition of 'adverse impact' (Article 3), AND how does the 'prioritisation' mechanism for addressing potential impacts (Article 9) interact with the civil liability provisions (Article 29)?",
    
    # Q140
    "How does the AI Act (2024/1689) definition of 'biometric data' (Article 3(34)) interact with GDPR Article 9 special categories—specifically, for AI systems processing biometric data for identification, do both regulatory regimes apply simultaneously?",
    
    # Q141
    "Under the UCC (952/2013), what is the difference between 'temporary admission' and 'inward processing' procedures, AND how does duty relief under each procedure interact with anti-dumping duties on the processed goods?",
    
    # Q142
    "Comparing Directive 2009/138/EC (Solvency II) and Regulation (EU) 2020/852 (Taxonomy): Under the recent delegated acts, how must insurers disclose taxonomy-aligned investments, and does this interact with the SCR calculation for green assets?",
    
    # Q143
    "Under the European Accessibility Act (2019/882), what are the functional accessibility requirements for 'e-commerce services' (Annex I, Section IV), AND how do these interact with the web accessibility requirements under Directive 2016/2102—is there overlap for public sector e-commerce?",
    
    # Q144
    "How does the Platform Work Directive (2024/2831) presumption of employment (Article 5) interact with Regulation 883/2004 on applicable social security legislation—if the presumption applies, which Member State's social security system covers the worker?",
    
    # Q145
    "Under the Clinical Trials Regulation (536/2014), what is the role of the 'reporting Member State' in the authorisation procedure (Article 6), AND how does the 'tacit approval' mechanism interact with ethical committee opinions from 'concerned Member States'?",
    
    # Q146
    "Comparing Regulation (EU) 2017/1001 (EUTMR) and Directive (EU) 2015/2436 (TMD): For a trademark registered in both the EU register and a national register, what is the priority rule in case of conflicting earlier rights, and does EU law impose a coexistence framework?",
    
    # Q147
    "Under the Cyber Resilience Act (2024/2847), what is the definition of 'products with digital elements,' AND how do the essential requirements (Annex I) interact with the CE marking requirements under the Radio Equipment Directive (2014/53/EU) for connected devices?",
    
    # Q148
    "How does the Data Act (2023/2854) right of data access (Article 4) interact with GDPR data portability (Article 20)—specifically, for IoT device data generated by a user, which right applies and can they be exercised cumulatively?",
    
    # Q149
    "Under the Packaging and Packaging Waste Regulation (2024/3012), what are the 2030 recycled content targets for plastic packaging, AND how do these interact with the food-contact material requirements under Regulation (EC) No 1935/2004—can recycled content be used for food-contact plastic packaging?",
    
    # Q150
    "Comparing Regulation (EU) 2018/302 (Geo-blocking) and Directive 2006/123/EC (Services): For a B2B service provider offering different prices based on customer nationality, does the geo-blocking regulation apply, and if not, does the Services Directive's non-discrimination principle provide equivalent protection?",
]


async def send_query(client: httpx.AsyncClient, question: str, query_num: int) -> dict:
    """Send a single query and return results with timing."""
    start_time = time.time()
    
    try:
        response = await client.post(
            API_URL,
            json={"query": question},
            timeout=TIMEOUT
        )
        elapsed = round(time.time() - start_time, 2)
        
        if response.status_code == 200:
            data = response.json()
            
            # Full contexts for internal use (markdown report)
            full_contexts = data.get("contexts", [])
            
            # Filtered contexts for JSON file (reduce size)
            # Include: id, text (truncated to ~200 tokens), distance, and CELEX ID
            filtered_contexts = [
                {
                    "id": ctx.get("id"),
                    "celex": ctx.get("metadata", {}).get("celex_id") or ctx.get("metadata", {}).get("CELEX"),
                    "text": ctx.get("text", "")[:800] + ("..." if len(ctx.get("text", "")) > 800 else ""),  # ~200 tokens
                    "distance": ctx.get("distance")
                }
                for ctx in full_contexts
            ]
            
            result = {
                "query_number": query_num,
                "question": question,
                "status": "success",
                "elapsed_seconds": elapsed,
                "answer": data.get("answer", ""),
                "contexts": filtered_contexts,  # Reduced contexts for JSON
                "_full_contexts": full_contexts  # Keep full for markdown (not saved to JSON)
            }
        else:
            result = {
                "query_number": query_num,
                "question": question,
                "status": "error",
                "elapsed_seconds": elapsed,
                "error": f"HTTP {response.status_code}: {response.text[:500]}"
            }
            
    except httpx.TimeoutException:
        elapsed = round(time.time() - start_time, 2)
        result = {
            "query_number": query_num,
            "question": question,
            "status": "timeout",
            "elapsed_seconds": elapsed,
            "error": f"Request timed out after {TIMEOUT}s"
        }
        
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        result = {
            "query_number": query_num,
            "question": question,
            "status": "error",
            "elapsed_seconds": elapsed,
            "error": str(e)
        }
    
    # Save individual result (without _full_contexts to reduce JSON size)
    result_file = OUTPUT_DIR / f"query_{query_num:03d}.json"
    json_result = {k: v for k, v in result.items() if not k.startswith("_")}
    with open(result_file, "w", encoding="utf-8") as f:
        json.dump(json_result, f, indent=2, ensure_ascii=False)
    
    return result


async def run_tests():
    """Run all test queries sequentially."""
    results = []
    total_start = time.time()
    
    async with httpx.AsyncClient() as client:
        for i, question in enumerate(TEST_QUESTIONS, 1):
            print(f"\n{'='*80}")
            print(f"Query {i}/{len(TEST_QUESTIONS)}")
            print(f"{'='*80}")
            print(f"Q: {question[:100]}...")
            
            result = await send_query(client, question, i)
            results.append(result)
            
            status_emoji = "✅" if result["status"] == "success" else "❌" if result["status"] == "error" else "⏱️"
            print(f"{status_emoji} Status: {result['status']} | Time: {result['elapsed_seconds']}s")
            
            if result["status"] == "success":
                answer_preview = result["answer"][:200] if result["answer"] else "No answer"
                print(f"A: {answer_preview}...")
    
    total_elapsed = time.time() - total_start
    
    # Generate summary report
    summary = {
        "test_run": {
            "timestamp": datetime.now().isoformat(),
            "total_queries": len(TEST_QUESTIONS),
            "total_elapsed_seconds": round(total_elapsed, 2),
            "avg_seconds_per_query": round(total_elapsed / len(TEST_QUESTIONS), 2)
        },
        "statistics": {
            "successful": sum(1 for r in results if r["status"] == "success"),
            "timeouts": sum(1 for r in results if r["status"] == "timeout"),
            "errors": sum(1 for r in results if r["status"] == "error")
        },
        "results": results
    }
    
    # Save complete report (with filtered contexts for JSON size reduction)
    report_file = OUTPUT_DIR / f"test_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    json_summary = {
        "test_run": summary["test_run"],
        "statistics": summary["statistics"],
        "results": [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]
    }
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(json_summary, f, indent=2, ensure_ascii=False)
    
    # Generate human-readable markdown report
    markdown_file = OUTPUT_DIR / f"test_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    generate_markdown_report(summary, markdown_file)
    
    # Print summary
    print("\n" + "="*80)
    print("TEST SUITE COMPLETED")
    print("="*80)
    print(f"Total Time: {total_elapsed/60:.2f} minutes")
    print(f"Successful: {summary['statistics']['successful']}/{len(TEST_QUESTIONS)}")
    print(f"Timeouts: {summary['statistics']['timeouts']}")
    print(f"Errors: {summary['statistics']['errors']}")
    print(f"\n📊 Full report saved to: {report_file}")
    print(f"📄 Markdown report: {markdown_file}")
    print(f"📁 Individual results: {OUTPUT_DIR}/query_*.json")
    print("="*80 + "\n")


def generate_markdown_report(summary: dict, output_path: Path):
    """Generate a human-readable markdown report with category sections."""
    
    # Define category boundaries for EUR-Lex Sector 3 tests
    categories = [
        {
            "name": "Annex Blindness (Structured Data Retrieval)",
            "start": 1,
            "end": 50,
            "description": "Tests precision retrieval from nested tables, cross-referenced annexes, conditional values, and edge-case parameters."
        },
        {
            "name": "Short Contexts (Conversational Memory)",
            "start": 51,
            "end": 100,
            "description": "Tests the system's ability to resolve ambiguous pronouns, elliptical references, and implicit context. Turn 2 deliberately uses vague language."
        },
        {
            "name": "Multiquery (Complex Compound Queries)",
            "start": 101,
            "end": 150,
            "description": "Tests retrieval and synthesis from multiple distinct provisions, often across different regulations with conditional logic."
        }
    ]
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("# EUR-Lex Sector 3 RAG Test Report\n\n")
        f.write("## Expert-Level Legal AI Evaluation\n\n")
        f.write(f"**Date:** {summary['test_run']['timestamp']}\n\n")
        f.write(f"**Total Queries:** {summary['test_run']['total_queries']}\n\n")
        f.write(f"**Total Time:** {summary['test_run']['total_elapsed_seconds']/60:.2f} minutes\n\n")
        f.write(f"**Average Time per Query:** {summary['test_run']['avg_seconds_per_query']:.2f}s\n\n")
        f.write(f"**Success Rate:** {summary['statistics']['successful']}/{summary['test_run']['total_queries']} ")
        f.write(f"({summary['statistics']['successful']/summary['test_run']['total_queries']*100:.1f}%)\n\n")
        
        # Category-wise statistics
        f.write("## Performance by Category\n\n")
        f.write("| Category | Questions | Successful | Avg Time (s) | Description |\n")
        f.write("|----------|-----------|------------|-------------|-------------|\n")
        
        for cat in categories:
            cat_results = [r for r in summary["results"] if cat["start"] <= r["query_number"] <= cat["end"]]
            cat_success = sum(1 for r in cat_results if r["status"] == "success")
            cat_avg_time = sum(r["elapsed_seconds"] for r in cat_results) / len(cat_results) if cat_results else 0
            desc_short = cat["description"][:50] + "..." if len(cat["description"]) > 50 else cat["description"]
            f.write(f"| {cat['name']} | {cat['start']}-{cat['end']} | {cat_success}/{len(cat_results)} | {cat_avg_time:.2f} | {desc_short} |\n")
        
        f.write("\n---\n\n")
        f.write("## Table of Contents\n\n")
        for cat in categories:
            f.write(f"- [{cat['name']} (Q{cat['start']}-Q{cat['end']})](#category-{cat['start']}-{cat['end']})\n")
        
        f.write("\n---\n\n")
        
        # Organize results by category
        for cat in categories:
            f.write(f"# Category: {cat['name']}\n\n")
            f.write(f"**Questions {cat['start']}-{cat['end']}**\n\n")
            f.write(f"*{cat['description']}*\n\n")
            f.write(f"<a name=\"category-{cat['start']}-{cat['end']}\"></a>\n\n")
            
            cat_results = [r for r in summary["results"] if cat["start"] <= r["query_number"] <= cat["end"]]
            
            for result in cat_results:
                num = result["query_number"]
                f.write(f"## Query {num}\n\n")
                f.write(f"**Question:** {result['question']}\n\n")
                f.write(f"**Status:** {result['status'].upper()}\n\n")
                f.write(f"**Response Time:** {result['elapsed_seconds']}s\n\n")
                
                if result["status"] == "success":
                    f.write(f"### Answer\n\n")
                    f.write(f"{result['answer']}\n\n")
                    
                    # Use full contexts if available (has metadata), otherwise fall back to filtered contexts
                    contexts_to_display = result.get("_full_contexts", result.get("contexts", []))
                    
                    f.write(f"### Retrieved Contexts ({len(contexts_to_display)} chunks)\n\n")
                    f.write("| # | CELEX | Distance | Chunk Index | Preview |\n")
                    f.write("|---|-------|----------|-------------|----------|\n")
                    
                    for i, ctx in enumerate(contexts_to_display[:10], 1):  # Show top 10
                        # Try to get metadata if available
                        metadata = ctx.get('metadata', {})
                        celex = metadata.get('celex_id') or metadata.get('CELEX') or ctx.get('id', 'N/A')
                        dist = ctx.get('distance', 'N/A')
                        if isinstance(dist, float):
                            dist = f"{dist:.4f}"
                        chunk_idx = metadata.get('chunk_index', 'N/A')
                        
                        # Get text preview
                        text = ctx.get('text', '')
                        preview = text[:50].replace('\n', ' ') if text else ''
                        f.write(f"| {i} | {celex} | {dist} | {chunk_idx} | {preview}... |\n")
                    
                    if len(contexts_to_display) > 10:
                        f.write(f"\n*...and {len(contexts_to_display) - 10} more contexts*\n")
                        
                elif result["status"] == "error" or result["status"] == "timeout":
                    f.write(f"**Error:** {result.get('error', 'Unknown error')}\n\n")
                
                f.write("\n---\n\n")
            
            f.write("\n\n")


def print_questions_by_category():
    """Utility function to print all questions organized by category."""
    categories = [
        ("ANNEX BLINDNESS (Structured Data Retrieval)", 0, 50),
        ("SHORT CONTEXTS (Conversational Memory)", 50, 100),
        ("MULTIQUERY (Complex Compound Queries)", 100, 150),
    ]
    
    for cat_name, start, end in categories:
        print(f"\n{'='*80}")
        print(f"{cat_name}")
        print(f"{'='*80}\n")
        for i, q in enumerate(TEST_QUESTIONS[start:end], start + 1):
            print(f"Q{i}: {q}\n")


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1 and sys.argv[1] == "--list":
        print_questions_by_category()
    else:
        print("\n🚀 Starting EUR-Lex Sector 3 RAG Test Suite...\n")
        print("Testing 150 expert-level legal queries across 3 categories:")
        print("  • Annex Blindness (Q1-50): Structured data retrieval")
        print("  • Short Contexts (Q51-100): Conversational memory")
        print("  • Multiquery (Q101-150): Complex compound queries")
        print("\n")
        asyncio.run(run_tests())
