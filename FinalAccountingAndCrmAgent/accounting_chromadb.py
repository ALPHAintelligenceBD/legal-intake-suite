"""
accounting_chromadb.py - ChromaDB Semantic Accounting Storage
==============================================================
Manages the semantic_accounting_info_db ChromaDB collection for
natural language search over accounting data.

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

import os
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
import uuid

try:
    import chromadb
    from chromadb.config import Settings
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False
    chromadb = None

# =============================================================================
# CONFIGURATION
# =============================================================================

# ChromaDB path - stored in same directory as this file by default
# NOTE: Change this path for production deployment
CHROMA_PATH = os.getenv(
    "ACCOUNTING_CHROMA_PATH",
    os.path.join(os.path.dirname(__file__), "chroma_accounting")
)

# Collection name
COLLECTION_NAME = "semantic_accounting_info"

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("AccountingChromaDB")


# =============================================================================
# CHROMADB CLIENT SINGLETON
# =============================================================================

_chroma_client = None
_collection = None


def get_chroma_client():
    """
    Get the ChromaDB client singleton.

    Returns:
        chromadb.PersistentClient: The ChromaDB client
    """
    global _chroma_client

    if not CHROMADB_AVAILABLE:
        logger.warning("ChromaDB not available. Install with: pip install chromadb")
        return None

    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(
            path=CHROMA_PATH,
            settings=Settings(
                anonymized_telemetry=False,
                allow_reset=True,
            )
        )
        logger.info(f"ChromaDB client initialized at: {CHROMA_PATH}")

    return _chroma_client


def get_accounting_collection():
    """
    Get the semantic_accounting_info collection.

    Creates the collection if it doesn't exist.

    Returns:
        chromadb.Collection: The accounting collection
    """
    global _collection

    if not CHROMADB_AVAILABLE:
        return None

    if _collection is None:
        client = get_chroma_client()
        if client:
            _collection = client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"description": "Semantic accounting information for lawyer search"}
            )
            logger.info(f"Collection '{COLLECTION_NAME}' ready with {_collection.count()} documents")

    return _collection


# =============================================================================
# DOCUMENT GENERATION HELPERS
# =============================================================================

def generate_client_document(
    client_name: str,
    intake_date: str,
    work_type: Optional[str],
    payment_terms_days: int
) -> str:
    """
    Generate a searchable document for a client.

    Args:
        client_name: Client display name
        intake_date: Date of client intake
        work_type: Type of work
        payment_terms_days: Payment terms in days

    Returns:
        str: Document text for semantic search
    """
    work_type_str = work_type or "General legal services"
    return (
        f"Client {client_name} intake on {intake_date}, "
        f"work type: {work_type_str}, "
        f"payment terms: {payment_terms_days} days"
    )


def generate_invoice_document(
    invoice_number: int,
    client_name: str,
    amount: float,
    work_summary: Optional[str],
    status: str,
    due_date: str,
    case_title: Optional[str] = None
) -> str:
    """
    Generate a searchable document for an invoice.

    Args:
        invoice_number: Invoice number
        client_name: Client name
        amount: Total amount
        work_summary: Summary of work performed
        status: Payment status
        due_date: Due date
        case_title: Case title (optional)

    Returns:
        str: Document text for semantic search
    """
    summary = work_summary or "Legal services"
    case_str = f" for case '{case_title}'" if case_title else ""
    return (
        f"Invoice #{invoice_number} for {client_name}{case_str}, "
        f"${amount:.2f}, {summary[:200]}, "
        f"status: {status}, due: {due_date}"
    )


def generate_payment_document(
    invoice_number: int,
    amount: float,
    payment_date: str,
    client_name: str
) -> str:
    """
    Generate a searchable document for a payment.

    Args:
        invoice_number: Invoice number
        amount: Amount paid
        payment_date: Date of payment
        client_name: Client name

    Returns:
        str: Document text for semantic search
    """
    return (
        f"Payment received: Invoice #{invoice_number}, "
        f"${amount:.2f}, {payment_date}, from {client_name}"
    )


def generate_case_document(
    case_id: str,
    case_title: str,
    client_name: str,
    status: str,
    total_billed: float
) -> str:
    """
    Generate a searchable document for a case summary.

    Args:
        case_id: Case ID
        case_title: Case title
        client_name: Client name
        status: Case status
        total_billed: Total amount billed

    Returns:
        str: Document text for semantic search
    """
    return (
        f"Case {case_id}: {case_title} for {client_name}, "
        f"{status}, total billed: ${total_billed:.2f}"
    )


# =============================================================================
# STORAGE FUNCTIONS
# =============================================================================

def store_client_record(
    client_id: str,
    user_id: int,
    client_name: str,
    intake_date: str,
    work_type: Optional[str],
    payment_terms_days: int
) -> Optional[str]:
    """
    Store a client record in ChromaDB.

    Args:
        client_id: Unique client ID
        user_id: User ID (lawyer)
        client_name: Client name
        intake_date: Intake date
        work_type: Work type
        payment_terms_days: Payment terms

    Returns:
        str: Document ID if successful, None otherwise
    """
    collection = get_accounting_collection()
    if not collection:
        logger.warning("ChromaDB not available, skipping client storage")
        return None

    doc_id = f"client_{client_id}"
    document = generate_client_document(client_name, intake_date, work_type, payment_terms_days)

    try:
        collection.upsert(
            ids=[doc_id],
            documents=[document],
            metadatas=[{
                "record_type": "client",
                "record_id": client_id,
                "user_id": user_id,
                "client_name": client_name,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }]
        )
        logger.info(f"Stored client record: {doc_id}")
        return doc_id
    except Exception as e:
        logger.error(f"Failed to store client record: {e}")
        return None


def store_invoice_record(
    invoice_id: str,
    invoice_number: int,
    user_id: int,
    client_id: str,
    client_name: str,
    case_id: str,
    case_title: Optional[str],
    amount: float,
    work_summary: Optional[str],
    status: str,
    due_date: str
) -> Optional[str]:
    """
    Store an invoice record in ChromaDB.

    Args:
        invoice_id: Unique invoice ID
        invoice_number: Invoice number
        user_id: User ID (lawyer)
        client_id: Client ID
        client_name: Client name
        case_id: Case ID
        case_title: Case title
        amount: Total amount
        work_summary: Work summary
        status: Payment status
        due_date: Due date

    Returns:
        str: Document ID if successful, None otherwise
    """
    collection = get_accounting_collection()
    if not collection:
        logger.warning("ChromaDB not available, skipping invoice storage")
        return None

    doc_id = f"invoice_{invoice_id}"
    document = generate_invoice_document(
        invoice_number, client_name, amount, work_summary, status, due_date, case_title
    )

    try:
        collection.upsert(
            ids=[doc_id],
            documents=[document],
            metadatas=[{
                "record_type": "invoice",
                "record_id": invoice_id,
                "invoice_number": invoice_number,
                "user_id": user_id,
                "client_id": client_id,
                "case_id": case_id,
                "status": status,
                "amount": amount,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }]
        )
        logger.info(f"Stored invoice record: {doc_id}")
        return doc_id
    except Exception as e:
        logger.error(f"Failed to store invoice record: {e}")
        return None


def store_payment_record(
    payment_log_id: str,
    invoice_id: str,
    invoice_number: int,
    user_id: int,
    client_name: str,
    amount: float,
    payment_date: str
) -> Optional[str]:
    """
    Store a payment record in ChromaDB.

    Args:
        payment_log_id: Unique payment log ID
        invoice_id: Invoice ID
        invoice_number: Invoice number
        user_id: User ID (lawyer)
        client_name: Client name
        amount: Amount paid
        payment_date: Payment date

    Returns:
        str: Document ID if successful, None otherwise
    """
    collection = get_accounting_collection()
    if not collection:
        logger.warning("ChromaDB not available, skipping payment storage")
        return None

    doc_id = f"payment_{payment_log_id}"
    document = generate_payment_document(invoice_number, amount, payment_date, client_name)

    try:
        collection.upsert(
            ids=[doc_id],
            documents=[document],
            metadatas=[{
                "record_type": "payment",
                "record_id": payment_log_id,
                "invoice_id": invoice_id,
                "user_id": user_id,
                "amount": amount,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }]
        )
        logger.info(f"Stored payment record: {doc_id}")
        return doc_id
    except Exception as e:
        logger.error(f"Failed to store payment record: {e}")
        return None


def store_case_summary(
    case_id: str,
    user_id: int,
    case_title: str,
    client_name: str,
    status: str,
    total_billed: float
) -> Optional[str]:
    """
    Store a case summary in ChromaDB.

    Args:
        case_id: Case ID
        user_id: User ID (lawyer)
        case_title: Case title
        client_name: Client name
        status: Case status
        total_billed: Total billed amount

    Returns:
        str: Document ID if successful, None otherwise
    """
    collection = get_accounting_collection()
    if not collection:
        logger.warning("ChromaDB not available, skipping case storage")
        return None

    doc_id = f"case_{case_id}_{user_id}"
    document = generate_case_document(case_id, case_title, client_name, status, total_billed)

    try:
        collection.upsert(
            ids=[doc_id],
            documents=[document],
            metadatas=[{
                "record_type": "case",
                "record_id": case_id,
                "user_id": user_id,
                "status": status,
                "total_billed": total_billed,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }]
        )
        logger.info(f"Stored case summary: {doc_id}")
        return doc_id
    except Exception as e:
        logger.error(f"Failed to store case summary: {e}")
        return None


def update_invoice_status(invoice_id: str, new_status: str, amount_paid: float) -> bool:
    """
    Update an invoice's status in ChromaDB.

    Args:
        invoice_id: Invoice ID
        new_status: New payment status
        amount_paid: New amount paid

    Returns:
        bool: True if successful, False otherwise
    """
    collection = get_accounting_collection()
    if not collection:
        return False

    doc_id = f"invoice_{invoice_id}"

    try:
        # Get existing document
        result = collection.get(ids=[doc_id], include=["documents", "metadatas"])
        if not result["ids"]:
            logger.warning(f"Invoice {invoice_id} not found in ChromaDB")
            return False

        # Update metadata
        metadata = result["metadatas"][0]
        metadata["status"] = new_status
        metadata["amount_paid"] = amount_paid
        metadata["updated_at"] = datetime.now(timezone.utc).isoformat()

        # Regenerate document with new status
        document = result["documents"][0]
        # Replace status in document
        if "status: unpaid" in document:
            document = document.replace("status: unpaid", f"status: {new_status}")
        elif "status: partial" in document:
            document = document.replace("status: partial", f"status: {new_status}")
        elif "status: paid" in document:
            document = document.replace("status: paid", f"status: {new_status}")

        collection.upsert(
            ids=[doc_id],
            documents=[document],
            metadatas=[metadata]
        )
        logger.info(f"Updated invoice status in ChromaDB: {invoice_id} -> {new_status}")
        return True
    except Exception as e:
        logger.error(f"Failed to update invoice status: {e}")
        return False


# =============================================================================
# SEARCH FUNCTIONS
# =============================================================================

def search_accounting_info(
    query: str,
    user_id: int,
    n_results: int = 5,
    record_type: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Search the accounting ChromaDB for relevant records.

    Args:
        query: Natural language search query
        user_id: User ID to filter by
        n_results: Maximum number of results
        record_type: Optional filter by record type (client, invoice, payment, case)

    Returns:
        List of matching records with documents and metadata
    """
    collection = get_accounting_collection()
    if not collection:
        logger.warning("ChromaDB not available, returning empty results")
        return []

    try:
        # Build where filter
        where_filter = {"user_id": user_id}
        if record_type:
            where_filter["record_type"] = record_type

        results = collection.query(
            query_texts=[query],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"]
        )

        # Format results
        formatted = []
        if results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                formatted.append({
                    "id": doc_id,
                    "document": results["documents"][0][i] if results["documents"] else "",
                    "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                    "distance": results["distances"][0][i] if results["distances"] else 0,
                })

        logger.info(f"Search returned {len(formatted)} results for query: {query[:50]}...")
        return formatted

    except Exception as e:
        logger.error(f"Search failed: {e}")
        return []


def get_pending_invoices_summary(user_id: int) -> Dict[str, Any]:
    """
    Get a summary of pending (unpaid/partial) invoices for a user.

    Used for building the context snippet appended to Accountant AI prompts.

    Args:
        user_id: User ID

    Returns:
        Dict with counts and totals
    """
    collection = get_accounting_collection()
    if not collection:
        return {"unpaid_count": 0, "partial_count": 0, "total_outstanding": 0}

    try:
        # Query for unpaid invoices
        unpaid = collection.get(
            where={"$and": [{"user_id": user_id}, {"record_type": "invoice"}, {"status": "unpaid"}]},
            include=["metadatas"]
        )

        # Query for partial invoices
        partial = collection.get(
            where={"$and": [{"user_id": user_id}, {"record_type": "invoice"}, {"status": "partial"}]},
            include=["metadatas"]
        )

        unpaid_total = sum(m.get("amount", 0) for m in (unpaid["metadatas"] or []))
        partial_total = sum(
            m.get("amount", 0) - m.get("amount_paid", 0)
            for m in (partial["metadatas"] or [])
        )

        return {
            "unpaid_count": len(unpaid["ids"]) if unpaid["ids"] else 0,
            "partial_count": len(partial["ids"]) if partial["ids"] else 0,
            "total_outstanding": unpaid_total + partial_total,
        }
    except Exception as e:
        logger.error(f"Failed to get pending invoices summary: {e}")
        return {"unpaid_count": 0, "partial_count": 0, "total_outstanding": 0}


def delete_record(doc_id: str) -> bool:
    """
    Delete a record from ChromaDB.

    Args:
        doc_id: Document ID to delete

    Returns:
        bool: True if successful, False otherwise
    """
    collection = get_accounting_collection()
    if not collection:
        return False

    try:
        collection.delete(ids=[doc_id])
        logger.info(f"Deleted record: {doc_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to delete record: {e}")
        return False


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def get_collection_stats() -> Dict[str, Any]:
    """
    Get statistics about the accounting ChromaDB collection.

    Returns:
        Dict with collection statistics
    """
    collection = get_accounting_collection()
    if not collection:
        return {"status": "unavailable", "count": 0}

    try:
        count = collection.count()
        return {
            "status": "available",
            "collection_name": COLLECTION_NAME,
            "document_count": count,
            "path": CHROMA_PATH,
        }
    except Exception as e:
        logger.error(f"Failed to get collection stats: {e}")
        return {"status": "error", "error": str(e)}


def reset_collection() -> bool:
    """
    Reset the accounting ChromaDB collection.
    WARNING: This deletes all data!

    Returns:
        bool: True if successful, False otherwise
    """
    global _collection

    client = get_chroma_client()
    if not client:
        return False

    try:
        client.delete_collection(COLLECTION_NAME)
        _collection = None
        logger.warning(f"Collection '{COLLECTION_NAME}' deleted")
        # Recreate
        get_accounting_collection()
        return True
    except Exception as e:
        logger.error(f"Failed to reset collection: {e}")
        return False


# =============================================================================
# INITIALIZATION
# =============================================================================

def init_chromadb():
    """
    Initialize the ChromaDB collection.
    Call this on application startup.
    """
    collection = get_accounting_collection()
    if collection:
        logger.info(f"ChromaDB initialized: {get_collection_stats()}")
    else:
        logger.warning("ChromaDB initialization failed or unavailable")


if __name__ == "__main__":
    init_chromadb()
    print(get_collection_stats())
