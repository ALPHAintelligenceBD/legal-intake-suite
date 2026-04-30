"""
Automated RAG Testing Script - Annex Blindness Testing
Sends 100 queries targeting tabular/structured data in EUR-Lex Sector 3 (Agriculture)
to test embedding system's ability to retrieve information from annexes and tables.
"""

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
import httpx

# Configuration
API_URL = "http://localhost:8000/search"
OUTPUT_DIR = Path("test_results_annex")
TIMEOUT = 1500  # 25 minutes per query

# Create output directory
OUTPUT_DIR.mkdir(exist_ok=True)

# 100 Test Questions - Targeting Annex/Tabular Data in EUR-Lex Sector 3
TEST_QUESTIONS = [
    # ========== CN Code & Product Classification Tables (Questions 1-20) ==========
    "What is the CN code for frozen beef carcasses and half-carcasses in the EU tariff schedule?",
    "Which CN codes fall under the category 'durum wheat' in Annex I of the common organization of agricultural markets?",
    "What product classification does CN code 0207 14 10 correspond to in EU poultry regulations?",
    "According to the annexes, which CN codes are covered by the olive oil import regime?",
    "What are the specific CN codes listed for 'raw cane sugar for refining' in the sugar regulation annexes?",
    "Which products fall under CN heading 1001 according to the cereals market organization annex?",
    "What is the full list of CN codes for rice products eligible for intervention buying?",
    "According to Annex I, which CN codes correspond to 'butter and other fats derived from milk'?",
    "What CN subheadings are specified for 'fresh or chilled bovine meat' in the beef import tables?",
    "Which products are classified under CN code 2204 in the wine sector annex tables?",
    "What are the specific eight-digit CN codes for skimmed milk powder in the dairy annex?",
    "According to the product tables, what CN codes cover 'isoglucose' in the sugar regime?",
    "Which CN codes are listed for 'virgin olive oil' versus 'lampante olive oil' in Annex XV?",
    "What products fall under CN heading 1701 according to the sugar market organization annex?",
    "According to the cereals annex, which CN codes qualify for export refunds on wheat flour?",
    "What are the CN codes specified for 'live bovine animals' in the beef import quota tables?",
    "Which specific CN codes cover 'prepared or preserved tomatoes' in the processed fruit annexes?",
    "According to Annex VII, what CN codes correspond to different categories of eggs?",
    "What is the complete CN code for 'frozen chicken leg quarters' in the poultry annex tables?",
    "Which CN codes are specified for 'wine vinegar' in the vinegar classification annex?",

    # ========== Tariff Rates & Quota Volumes (Questions 21-40) ==========
    "What is the in-quota tariff rate for high-quality beef under the Hilton quota according to the annex tables?",
    "According to the quota annex, what is the annual volume in tonnes for the GATT beef quota?",
    "What specific duty rate applies to CN code 1701 99 10 according to the sugar tariff table?",
    "What is the erga omnes tariff rate for butter imports listed in Annex I of the dairy regulation?",
    "According to the TRQ tables, what is the quota volume for New Zealand butter imports?",
    "What are the specific tariff rates per 100 kg for different categories of rice in the import duty table?",
    "According to the annex, what is the reduced duty rate for bananas under the tariff quota?",
    "What is the in-quota duty for garlic imports from China according to the quota management annex?",
    "What annual quota volume is specified for imports of frozen beef from Australia in the annex tables?",
    "According to the tariff schedule annex, what is the specific duty for glucose syrup (CN 1702 30)?",
    "What is the MFN duty rate for oranges imported outside the entry price system according to the citrus annex?",
    "According to the quota tables, what volume is allocated for poultry imports from Brazil?",
    "What specific ad valorem duty applies to table wines under CN 2204 21 according to the wine annex?",
    "What is the annual TRQ volume for sheep meat imports from New Zealand listed in the annex?",
    "According to the cereals annex, what is the import duty per tonne for maize?",
    "What in-quota tariff applies to rice imports from Bangladesh under the EBA annex provisions?",
    "According to the annex tables, what is the specific duty for whey powder imports?",
    "What quota volume is allocated for Canadian wheat under the CETA annex schedules?",
    "What is the tariff rate specified in the annex for mushroom imports under CN 0709 51?",
    "According to the sugar annex, what is the CXL quota volume for raw cane sugar?",

    # ========== Numeric Thresholds & Limits (Questions 41-60) ==========
    "What is the minimum protein content percentage required for durum wheat intervention according to Annex I?",
    "According to the wine annex tables, what is the maximum volatile acidity limit for quality wines in meq/l?",
    "What is the maximum moisture content specified in the annex for cereals eligible for intervention?",
    "According to Annex II, what is the minimum fat content required for 'butter' classification?",
    "What are the minimum Brix values specified in the fruit juice annex for different juice types?",
    "According to the olive oil annex, what is the maximum acidity level for 'extra virgin' classification?",
    "What is the minimum sugar content in degrees Brix required for table grapes in Annex I?",
    "According to the egg marketing annex, what is the minimum weight in grams for 'large' eggs (Class L)?",
    "What maximum residue level for aflatoxins in cereals is specified in the food safety annex tables?",
    "According to the dairy annex, what is the minimum dry matter content for milk powder?",
    "What is the maximum water content percentage allowed for honey according to Annex II?",
    "According to the beef carcass classification annex, what weight range defines category 'A' young bulls?",
    "What is the minimum juice content percentage required for 'fruit nectar' in the annex definitions?",
    "According to the wine annex, what is the maximum total sulphur dioxide content in mg/l for red wines?",
    "What minimum cocoa butter content is specified in the chocolate products annex?",
    "According to Annex III, what is the maximum percentage of broken rice allowed in long-grain rice?",
    "What is the specific gravity minimum specified for orange juice in the quality standards annex?",
    "According to the poultry annex, what is the maximum water absorption limit for fresh chicken?",
    "What minimum olive oil content is required for 'olive oil spread' according to the fats annex table?",
    "According to the honey annex, what is the minimum diastase activity (Schade scale) required?",

    # ========== Aid Amounts & Support Rates (Questions 61-80) ==========
    "What is the basic payment per hectare specified in the CAP direct payments annex for region type 1?",
    "According to Annex II, what is the coupled support rate per head for suckler cows?",
    "What redistributive payment amount is specified in the annex for the first 30 hectares?",
    "According to the young farmers annex, what percentage top-up applies to the basic payment?",
    "What is the voluntary coupled support ceiling per hectare for protein crops listed in Annex X?",
    "According to the greening payment annex, what percentage of the national ceiling applies?",
    "What specific aid amount per hectolitre is listed in the wine restructuring annex tables?",
    "According to the school scheme annex, what is the maximum aid per child for fruit and vegetables?",
    "What storage aid rate per tonne per day is specified in the private storage annex for butter?",
    "According to Annex VI, what is the maximum intervention price for skimmed milk powder?",
    "What crisis reserve amount per Member State is listed in the agricultural crisis annex?",
    "According to the apiculture annex, what is the maximum co-financing rate for beekeeping programmes?",
    "What production aid per tonne is specified for processed tomato products in Annex VII?",
    "According to the organic farming annex, what additional payment per hectare applies for conversion?",
    "What is the degressive reduction percentage for payments above EUR 60,000 according to the capping annex?",
    "According to the small farmers scheme annex, what is the maximum annual payment amount?",
    "What specific amount per hectare is listed for crop-specific payment for cotton in the annex?",
    "According to Annex VIII, what is the aid intensity ceiling for producer organization investments?",
    "What is the national reserve percentage set aside according to the direct payments annex?",
    "According to the fruit and vegetables annex, what operational fund contribution rate applies?",

    # ========== Schedules, Dates & Reference Periods (Questions 81-100) ==========
    "What are the specific marketing year dates for cereals according to Annex I?",
    "According to the sugar annex, when does the sugar marketing year begin and end?",
    "What reference period dates are specified in the annex for establishing historical payment rights?",
    "According to the wine annex tables, what are the harvest declaration deadline dates?",
    "What are the application period dates for the single payment scheme listed in the annex?",
    "According to Annex III, what is the phasing-in schedule for direct payments in new Member States?",
    "What specific dates are listed for the olive oil marketing year in the annex?",
    "According to the fruit and vegetables annex, what are the marketing standards period dates for apples?",
    "What transition period dates are specified in the annex for the elimination of export refunds?",
    "According to the dairy annex, what were the quota year dates before quota abolition?",
    "What convergence timeline dates are specified for the internal convergence of payment entitlements?",
    "According to Annex IV, what are the implementation dates for ecological focus areas?",
    "What are the notification deadlines listed in the annex for area-based support applications?",
    "According to the beef labelling annex, what traceability implementation dates are specified?",
    "What dates define the milk production reference period according to the quota annex?",
    "According to the biofuel annex, what are the phase-in dates for sustainability criteria?",
    "What opening and closing dates are specified for TRQ application periods in the import annex?",
    "According to Annex X, what are the planting rights deadline dates for vineyard restructuring?",
    "What specific review dates are listed in the annex for CMO regulation provisions?",
    "According to the CAP reform annex, what transitional dates apply for the shift to performance-based payments?",
]


async def send_query(client: httpx.AsyncClient, query_num: int, question: str) -> dict:
    """Send a single query to the RAG API and return response with metadata."""
    
    print(f"\n{'='*80}")
    print(f"Query {query_num}/{len(TEST_QUESTIONS)}: {question[:70]}...")
    print(f"{'='*80}")
    
    start_time = time.time()
    
    try:
        response = await client.post(
            API_URL,
            json={"query": question, "k": 64},
            timeout=TIMEOUT
        )
        response.raise_for_status()
        data = response.json()
        
        elapsed = time.time() - start_time
        
        result = {
            "query_number": query_num,
            "question": question,
            "timestamp": datetime.now().isoformat(),
            "elapsed_seconds": round(elapsed, 2),
            "status": "success",
            "answer": data.get("answer", ""),
            "contexts": [],
            "api_elapsed_ms": data.get("usage", {}).get("elapsed_ms", 0)
        }
        
        # Extract context details with distances
        for ctx in data.get("contexts", []):
            result["contexts"].append({
                "chunk_id": ctx.get("id"),
                "distance": round(ctx.get("distance", 0), 4),
                "celex": ctx.get("metadata", {}).get("CELEX") or ctx.get("metadata", {}).get("celex_id"),
                "chunk_index": ctx.get("metadata", {}).get("chunk_index"),
                "text_preview": ctx.get("text", "")[:200] + "..."
            })
        
        print(f"✅ Success in {elapsed:.2f}s | Answer length: {len(result['answer'])} chars | Contexts: {len(result['contexts'])}")
        
        return result
        
    except httpx.TimeoutException:
        elapsed = time.time() - start_time
        print(f"⏱️  Timeout after {elapsed:.2f}s")
        return {
            "query_number": query_num,
            "question": question,
            "timestamp": datetime.now().isoformat(),
            "elapsed_seconds": round(elapsed, 2),
            "status": "timeout",
            "error": f"Request timed out after {TIMEOUT}s"
        }
        
    except Exception as e:
        elapsed = time.time() - start_time
        print(f"❌ Error: {str(e)}")
        return {
            "query_number": query_num,
            "question": question,
            "timestamp": datetime.now().isoformat(),
            "elapsed_seconds": round(elapsed, 2),
            "status": "error",
            "error": str(e)
        }


async def run_tests():
    """Execute all test queries and save results."""
    
    print("\n" + "="*80)
    print("RAG API TESTING SUITE - ANNEX BLINDNESS TESTING")
    print("Testing retrieval from tabular/structured data in EUR-Lex Sector 3")
    print("="*80)
    print(f"Total Questions: {len(TEST_QUESTIONS)}")
    print(f"API Endpoint: {API_URL}")
    print(f"Output Directory: {OUTPUT_DIR}")
    print(f"Timeout per query: {TIMEOUT}s")
    print("="*80 + "\n")
    
    results = []
    start_time = time.time()
    
    async with httpx.AsyncClient() as client:
        for i, question in enumerate(TEST_QUESTIONS, start=1):
            result = await send_query(client, i, question)
            results.append(result)
            
            # Save individual result
            individual_file = OUTPUT_DIR / f"query_{i:03d}.json"
            with open(individual_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
            
            # Brief pause to avoid overwhelming API
            await asyncio.sleep(0.5)
    
    total_elapsed = time.time() - start_time
    
    # Generate summary report
    summary = {
        "test_run": {
            "timestamp": datetime.now().isoformat(),
            "test_type": "Annex Blindness Testing",
            "description": "Testing RAG retrieval from tabular/structured data in EUR-Lex Sector 3",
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
    
    # Save complete report
    report_file = OUTPUT_DIR / f"annex_test_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    
    # Generate human-readable markdown report
    markdown_file = OUTPUT_DIR / f"annex_test_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    generate_markdown_report(summary, markdown_file)
    
    # Print summary
    print("\n" + "="*80)
    print("TEST SUITE COMPLETED - ANNEX BLINDNESS TESTING")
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
    
    # Define category boundaries for Annex testing
    categories = [
        {"name": "CN Code & Product Classification Tables", "start": 1, "end": 20, 
         "description": "Tests retrieval of product codes, HS codes, and classification tables"},
        {"name": "Tariff Rates & Quota Volumes", "start": 21, "end": 40,
         "description": "Tests retrieval of specific duty rates, TRQ volumes, and tariff schedules"},
        {"name": "Numeric Thresholds & Limits", "start": 41, "end": 60,
         "description": "Tests retrieval of maximum/minimum limits, quality thresholds, and specifications"},
        {"name": "Aid Amounts & Support Rates", "start": 61, "end": 80,
         "description": "Tests retrieval of payment rates, aid ceilings, and financial support figures"},
        {"name": "Schedules, Dates & Reference Periods", "start": 81, "end": 100,
         "description": "Tests retrieval of marketing years, deadlines, and transitional dates"}
    ]
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("# RAG API Test Report - Annex Blindness Testing\n\n")
        f.write("## Testing retrieval from tabular/structured data in EUR-Lex Sector 3 (Agriculture)\n\n")
        f.write(f"**Date:** {summary['test_run']['timestamp']}\n\n")
        f.write(f"**Total Queries:** {summary['test_run']['total_queries']}\n\n")
        f.write(f"**Total Time:** {summary['test_run']['total_elapsed_seconds']/60:.2f} minutes\n\n")
        f.write(f"**Average Time per Query:** {summary['test_run']['avg_seconds_per_query']:.2f}s\n\n")
        f.write(f"**Success Rate:** {summary['statistics']['successful']}/{summary['test_run']['total_queries']} ")
        f.write(f"({summary['statistics']['successful']/summary['test_run']['total_queries']*100:.1f}%)\n\n")
        
        f.write("---\n\n")
        f.write("## Test Purpose\n\n")
        f.write("This test suite evaluates the RAG system's ability to retrieve information from:\n\n")
        f.write("- **Tables** with CN codes, tariff rates, and product classifications\n")
        f.write("- **Annexes** containing numeric thresholds, limits, and specifications\n")
        f.write("- **Schedules** with dates, deadlines, and reference periods\n")
        f.write("- **Structured data** such as aid amounts, quota volumes, and support rates\n\n")
        f.write("Poor performance indicates 'annex blindness' - the embedding system may not be\n")
        f.write("properly capturing structured/tabular information during ingestion.\n\n")
        
        # Category-wise statistics
        f.write("---\n\n")
        f.write("## Performance by Category\n\n")
        f.write("| Category | Questions | Successful | Avg Time (s) | Focus Area |\n")
        f.write("|----------|-----------|------------|-------------|------------|\n")
        
        for cat in categories:
            cat_results = [r for r in summary["results"] if cat["start"] <= r["query_number"] <= cat["end"]]
            cat_success = sum(1 for r in cat_results if r["status"] == "success")
            cat_avg_time = sum(r["elapsed_seconds"] for r in cat_results) / len(cat_results) if cat_results else 0
            f.write(f"| {cat['name']} | {cat['start']}-{cat['end']} | {cat_success}/{len(cat_results)} | {cat_avg_time:.2f} | {cat['description'][:40]}... |\n")
        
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
                    
                    f.write(f"### Retrieved Contexts ({len(result['contexts'])} chunks)\n\n")
                    f.write("| # | CELEX | Distance | Chunk Index | Preview |\n")
                    f.write("|---|-------|----------|-------------|----------|\n")
                    
                    for i, ctx in enumerate(result["contexts"][:10], 1):  # Show top 10
                        celex = ctx.get('celex', 'N/A')
                        dist = ctx.get('distance', 'N/A')
                        idx = ctx.get('chunk_index', 'N/A')
                        preview = ctx.get('text_preview', '')[:50].replace('\n', ' ').replace('|', '\\|')
                        f.write(f"| {i} | {celex} | {dist} | {idx} | {preview}... |\n")
                    
                    if len(result["contexts"]) > 10:
                        f.write(f"\n*...and {len(result['contexts']) - 10} more contexts*\n")
                        
                elif result["status"] == "error" or result["status"] == "timeout":
                    f.write(f"**Error:** {result.get('error', 'Unknown error')}\n\n")
                
                f.write("\n---\n\n")
            
            f.write("\n\n")


if __name__ == "__main__":
    print("\n🚀 Starting RAG API Test Suite - Annex Blindness Testing...\n")
    asyncio.run(run_tests())
