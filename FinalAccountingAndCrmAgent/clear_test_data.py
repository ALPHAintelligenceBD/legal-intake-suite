"""
clear_test_data.py - Clear Test Data Script
============================================
Clears all data from the accounting database and ChromaDB
for a fresh start before populating test data.

Usage:
    python clear_test_data.py

Author: BHR Receipt Agent
Version: 1.0.0
"""

import os
import sys
import shutil

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from accounting_db import ACCOUNTING_DB_PATH, get_accounting_db

# ChromaDB path
CHROMA_PATH = os.path.join(os.path.dirname(__file__), "chroma_accounting")


def clear_database():
    """Clear all data from the accounting database."""
    print("Clearing database...")

    # Tables to clear (in order to respect foreign keys)
    tables = [
        "invoice_line_items",
        "payment_log",
        "invoice_log",
        "notification_log",
        "reminder_log",
        "pending_approvals",
        "invoices",
        "clients",
        "scheduler_state",
        "tax_config",
    ]

    with get_accounting_db() as conn:
        cursor = conn.cursor()

        for table in tables:
            try:
                cursor.execute(f"DELETE FROM {table}")
                print(f"  Cleared {table}")
            except Exception as e:
                print(f"  Error clearing {table}: {e}")

    print("Database cleared")


def clear_chromadb():
    """Clear ChromaDB data by removing the directory."""
    print("Clearing ChromaDB...")

    if os.path.exists(CHROMA_PATH):
        try:
            shutil.rmtree(CHROMA_PATH)
            print(f"  Removed {CHROMA_PATH}")
        except Exception as e:
            print(f"  Error removing ChromaDB: {e}")
    else:
        print("  ChromaDB directory not found (already clean)")

    print("ChromaDB cleared")


def delete_database_file():
    """Optionally delete the entire database file."""
    if os.path.exists(ACCOUNTING_DB_PATH):
        try:
            os.remove(ACCOUNTING_DB_PATH)
            print(f"Deleted database file: {ACCOUNTING_DB_PATH}")
        except Exception as e:
            print(f"Error deleting database file: {e}")
    else:
        print("Database file not found")


def main():
    """Main execution function."""
    print("=" * 60)
    print("BHR Receipt Agent - Clear Test Data")
    print("=" * 60)

    # Ask for confirmation
    print("\nThis will delete all data from:")
    print(f"  - Database: {ACCOUNTING_DB_PATH}")
    print(f"  - ChromaDB: {CHROMA_PATH}")

    response = input("\nProceed? (y/N): ").strip().lower()

    if response != "y":
        print("Aborted.")
        return

    # Clear database
    if os.path.exists(ACCOUNTING_DB_PATH):
        clear_database()
    else:
        print("Database file not found - will be created fresh")

    # Clear ChromaDB
    clear_chromadb()

    # Ask if user wants to delete database file entirely
    response = input("\nAlso delete database file for complete reset? (y/N): ").strip().lower()
    if response == "y":
        delete_database_file()

    print("\n" + "=" * 60)
    print("Clear complete! Run 'python populate_test_data.py' to repopulate.")
    print("=" * 60)


if __name__ == "__main__":
    main()
