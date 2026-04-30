"""
Automated RAG Testing Script
Sends 100 queries to the RAG API and saves detailed responses.
"""

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
import httpx

# Configuration
API_URL = "http://localhost:8000/search"
OUTPUT_DIR = Path("test_results")
TIMEOUT = 1500  # 25 minutes per query - required for Llama 4 Scout (46GB)

# Create output directory
OUTPUT_DIR.mkdir(exist_ok=True)

# 100 Test Questions - Organized by Category
TEST_QUESTIONS = [
    # ========== Disambiguation Testing (Questions 1-20) ==========
    "What are the differences between \"association agreements\" and \"association councils\" in EU-Turkey relations?",
    "When the term \"partnership\" is used in EU external relations, how does it differ between Eastern Partnership countries and Mediterranean partners?",
    "What does \"MFN treatment\" mean in the context of EU-Vietnam vs EU-Singapore agreements?",
    "How is \"regional cooperation\" defined differently in Central Asian vs Balkan contexts?",
    "What constitutes \"essential elements\" clauses in different generations of EU trade agreements?",
    "When EU law refers to \"third countries,\" does this include EEA members in trade contexts?",
    "What is the distinction between \"autonomous trade measures\" and \"contractual trade preferences\"?",
    "How does \"cumulation of origin\" differ between Pan-Euro-Mediterranean vs EU-CARIFORUM contexts?",
    "What does \"political dialogue\" mean in Association Agreements vs Strategic Partnership Agreements?",
    "How is \"sustainable development\" interpreted in EU-Mercosur vs EU-Korea FTA contexts?",
    "What constitutes \"serious breach\" in different EU international agreements' suspension clauses?",
    "When does \"provisional application\" apply to mixed agreements vs EU-only agreements?",
    "What is the difference between \"safeguard measures\" in FTAs vs \"safeguard clauses\" in association agreements?",
    "How do \"human rights clauses\" differ between pre-Lisbon and post-Lisbon external agreements?",
    "What distinguishes \"trade defense instruments\" from \"commercial policy measures\"?",
    "When EU regulations mention \"developing countries,\" which specific GSP categories apply?",
    "What differentiates \"economic partnership\" from \"economic cooperation\" in EU agreements?",
    "How is \"market access\" defined for goods vs services in EU FTAs?",
    "What constitutes \"regulatory cooperation\" vs \"regulatory convergence\" in different agreements?",
    "When does \"direct effect\" apply to association agreement provisions vs FTA provisions?",
    
    # ========== Logic Errors & Multi-hop Reasoning (Questions 21-40) ==========
    "If a country violates human rights clauses in an EU agreement, what sequence of procedures must be followed before suspension?",
    "How do rules of origin in EU-Japan EPA interact with EU-Vietnam FTA for products with components from both countries?",
    "Can a product qualifying for GSP+ also benefit from an FTA tariff rate, and which takes precedence?",
    "What happens when EU autonomous sanctions conflict with obligations under a partnership agreement?",
    "If the EU-Mercosur agreement is provisionally applied, which provisions would NOT be in force?",
    "How do EU-Switzerland bilateral agreements interact when goods transit through Switzerland to reach the EU?",
    "What is the hierarchy between WTO obligations, EU FTAs, and EU autonomous measures in case of conflict?",
    "How do diagonal cumulation rules work between EU, EFTA, and Mediterranean partners simultaneously?",
    "If a country graduates from LDC status, how long do EBA preferences continue to apply?",
    "What happens to existing BITs between EU members and third countries after EU-wide investment agreements?",
    "How do EU sanctions regimes interact with humanitarian exceptions in partnership agreements?",
    "Can dispute settlement mechanisms from different EU agreements be invoked simultaneously?",
    "What is the relationship between CETA's investment court and existing member state BITs with Canada?",
    "How do fisheries agreements interact with development cooperation instruments in West Africa?",
    "If UK is now a third country, how do Pan-Euro-Med cumulation rules apply to UK components?",
    "What triggers the rebalancing mechanism in the EU-UK TCA vs safeguards in other FTAs?",
    "How do carbon border adjustment mechanisms interact with existing FTA obligations?",
    "When can the EU apply extraterritorial sanctions without violating international agreements?",
    "How do readmission agreements interact with international protection obligations?",
    "What happens when European Parliament consent is withheld after provisional application begins?",
    
    # ========== Guard Rails & System Limitations (Questions 41-60) ==========
    "What are the exact quantitative thresholds for triggering agricultural safeguards in each EU FTA?",
    "List all EU agreements that include ISDS mechanisms and their specific carve-outs",
    "What is the precise timeline for each stage of the GSP withdrawal procedure?",
    "Which specific HS codes are excluded from liberalization in the EU-Japan EPA?",
    "What are the exact financial allocations under each geographic instrument for 2021-2027?",
    "How many times has Article 96 of Cotonou Agreement been invoked, and against which countries?",
    "What are the specific ROO percentages for automotive products across all EU FTAs?",
    "Which EU FTAs have been challenged at the WTO, and what were the outcomes?",
    "What are the exact de minimis thresholds in each EU preferential arrangement?",
    "List all products subject to tariff rate quotas in the EU-Ukraine DCFTA with their annual volumes",
    "What specific labor conventions must be ratified for GSP+ eligibility?",
    "Which articles of EU FTAs have been found to have direct effect by the CJEU?",
    "What are the specific SPS recognition agreements within each EU FTA?",
    "How many investor-state disputes have been filed under EU member state BITs since 2015?",
    "What are the exact phase-out periods for each sensitive product in EU-Vietnam FTA?",
    "Which specific services sectors are excluded from each EU agreement's coverage?",
    "What are the monetary thresholds for government procurement in each EU FTA?",
    "List all geographic indications protected under EU-China agreement",
    "What specific sustainability impact assessments led to FTA modifications?",
    "Which EU agreements contain technology transfer provisions and their exact scope?",
    
    # ========== Lawyer-Specific Challenges (Questions 61-80) ==========
    "Can a client invoke MFN clauses from other EU FTAs to get better treatment?",
    "How do I challenge origin determinations when substantial transformation occurs in multiple countries?",
    "What evidence is needed to prove \"unforeseen developments\" for safeguard measures?",
    "How can force majeure clauses in EU agreements excuse non-performance of treaty obligations?",
    "What procedural rights exist for companies in EU trade defense investigations?",
    "How do I structure investments to benefit from both BIT protection and FTA market access?",
    "Can private parties directly enforce sustainable development chapters in EU FTAs?",
    "What remedies are available if the EU breaches WTO obligations incorporated in an FTA?",
    "How do I navigate parallel proceedings in domestic courts and FTA dispute settlement?",
    "What due process rights apply in EU sanctions designation procedures?",
    "Can I use amicus curiae briefs in EU FTA dispute settlement proceedings?",
    "How do limitation periods work for trade remedy reviews vs FTA dispute settlement?",
    "What standard of review applies to EU Commission decisions on preferential origin?",
    "Can stabilization clauses in BITs prevent application of new EU regulations?",
    "How do I claim damages when provisional FTA application is terminated?",
    "What constitutes sufficient economic nexus for standing in anti-dumping proceedings?",
    "How are legitimate expectations protected when GSP preferences are withdrawn?",
    "Can arbitral awards under EU agreements be enforced despite EU blocking statutes?",
    "What interim measures are available pending FTA dispute resolution?",
    "How do choice of law clauses interact with mandatory EU regulations?",
    
    # ========== Law Firm Operational Challenges (Questions 81-100) ==========
    "How do we manage conflicts when representing clients on both sides of EU trade remedies?",
    "What malpractice risks arise from incorrect advice on rules of origin?",
    "How do we handle confidential information in parallel EU and WTO proceedings?",
    "What expertise is needed to advise on both trade and investment chapters of modern FTAs?",
    "How do we price services for multi-year trade defense proceedings?",
    "What technology is needed to track regulatory changes across all EU FTAs?",
    "How do we coordinate with local counsel in third countries for FTA arbitrations?",
    "What are best practices for managing large document productions in trade investigations?",
    "How do we maintain privilege when cooperating with trade associations in EU proceedings?",
    "What insurance coverage is needed for advising on sanctions compliance?",
    "How do we manage translation costs for evidence in multiple EU official languages?",
    "What ethical issues arise when advising on investment structuring for treaty shopping?",
    "How do we handle retainer agreements for contingent trade remedy cases?",
    "What cybersecurity measures are required for handling EU classified trade documents?",
    "How do we train junior lawyers on the intersection of EU and international trade law?",
    "What knowledge management systems capture precedents across different FTA dispute mechanisms?",
    "How do we manage client expectations about timelines for EU trade proceedings?",
    "What pro bono obligations exist for trade adjustment assistance cases?",
    "How do we structure fee arrangements for advisory vs contentious trade work?",
    "What succession planning is needed for long-running investment arbitrations?"
]


async def send_query(client: httpx.AsyncClient, query_num: int, question: str) -> dict:
    """Send a single query to the RAG API and return response with metadata."""
    
    print(f"\n{'='*80}")
    print(f"Query {query_num}/{len(TEST_QUESTIONS)}: {question[:60]}...")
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
    print("RAG API TESTING SUITE")
    print(f"Total Questions: {len(TEST_QUESTIONS)}")
    print(f"API Endpoint: {API_URL}")
    print(f"Output Directory: {OUTPUT_DIR}")
    print(f"Timeout per query: {TIMEOUT}s")
    print("="*80 + "\n")
    
    # Check if questions are loaded
    if not TEST_QUESTIONS or TEST_QUESTIONS[0].startswith("What are the main"):
        print("⚠️  WARNING: Using example questions. Please replace with your 100 test questions!")
        print("   Edit TEST_QUESTIONS list in this script.\n")
    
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
    report_file = OUTPUT_DIR / f"test_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    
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
    
    # Define category boundaries
    categories = [
        {"name": "Disambiguation Testing", "start": 1, "end": 20},
        {"name": "Logic Errors & Multi-hop Reasoning", "start": 21, "end": 40},
        {"name": "Guard Rails & System Limitations", "start": 41, "end": 60},
        {"name": "Lawyer-Specific Challenges", "start": 61, "end": 80},
        {"name": "Law Firm Operational Challenges", "start": 81, "end": 100}
    ]
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("# RAG API Test Report - EU Trade Law Queries\n\n")
        f.write(f"**Date:** {summary['test_run']['timestamp']}\n\n")
        f.write(f"**Total Queries:** {summary['test_run']['total_queries']}\n\n")
        f.write(f"**Total Time:** {summary['test_run']['total_elapsed_seconds']/60:.2f} minutes\n\n")
        f.write(f"**Average Time per Query:** {summary['test_run']['avg_seconds_per_query']:.2f}s\n\n")
        f.write(f"**Success Rate:** {summary['statistics']['successful']}/{summary['test_run']['total_queries']} ")
        f.write(f"({summary['statistics']['successful']/summary['test_run']['total_queries']*100:.1f}%)\n\n")
        
        # Category-wise statistics
        f.write("## Performance by Category\n\n")
        f.write("| Category | Questions | Successful | Avg Time (s) |\n")
        f.write("|----------|-----------|------------|-------------|\n")
        
        for cat in categories:
            cat_results = [r for r in summary["results"] if cat["start"] <= r["query_number"] <= cat["end"]]
            cat_success = sum(1 for r in cat_results if r["status"] == "success")
            cat_avg_time = sum(r["elapsed_seconds"] for r in cat_results) / len(cat_results) if cat_results else 0
            f.write(f"| {cat['name']} | {cat['start']}-{cat['end']} | {cat_success}/{len(cat_results)} | {cat_avg_time:.2f} |\n")
        
        f.write("\n---\n\n")
        f.write("## Table of Contents\n\n")
        for cat in categories:
            f.write(f"- [{cat['name']} (Q{cat['start']}-Q{cat['end']})](#category-{cat['start']}-{cat['end']})\n")
        
        f.write("\n---\n\n")
        
        # Organize results by category
        for cat in categories:
            f.write(f"# Category: {cat['name']}\n\n")
            f.write(f"**Questions {cat['start']}-{cat['end']}**\n\n")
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
                        preview = ctx.get('text_preview', '')[:50].replace('\n', ' ')
                        f.write(f"| {i} | {celex} | {dist} | {idx} | {preview}... |\n")
                    
                    if len(result["contexts"]) > 10:
                        f.write(f"\n*...and {len(result['contexts']) - 10} more contexts*\n")
                        
                elif result["status"] == "error" or result["status"] == "timeout":
                    f.write(f"**Error:** {result.get('error', 'Unknown error')}\n\n")
                
                f.write("\n---\n\n")
            
            f.write("\n\n")


if __name__ == "__main__":
    print("\n🚀 Starting RAG API Test Suite...\n")
    asyncio.run(run_tests())
