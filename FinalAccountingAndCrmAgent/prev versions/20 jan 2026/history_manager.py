"""
history_manager.py - SQLite-based Conversation History Manager

Stores Q&A pairs per case_id in a global SQLite database.
Replaces the flawed ChromaDB-based semantic retrieval approach.

Schema:
    - id: INTEGER PRIMARY KEY
    - case_id: TEXT (identifies the case/conversation)
    - user_id: TEXT (identifies the lawyer for ownership)
    - turn_number: INTEGER (1, 2, 3... for ordering)
    - question: TEXT (user's query)
    - answer: TEXT (LLM's response)
    - timestamp: TEXT (ISO format)
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

# Default database path (same directory as chroma_qwen3)
DEFAULT_DB_PATH = "./conversation_history.db"


class HistoryManager:
    """Manages conversation history in SQLite database."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        """
        Initialize the history manager.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self._conn = None
        self._ensure_db_exists()

    def _get_connection(self) -> sqlite3.Connection:
        """Get or create a database connection."""
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        return self._conn

    def close(self) -> None:
        """Close the database connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _ensure_db_exists(self) -> None:
        """Create database and table if they don't exist."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        conn = self._get_connection()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                turn_number INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                timestamp TEXT NOT NULL
            )
        """)
        # Index for fast retrieval by case_id
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_case_id
            ON conversation_history(case_id)
        """)
        # Index for fast retrieval by user_id (for future multi-lawyer)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_id
            ON conversation_history(user_id)
        """)
        conn.commit()

    def get_next_turn_number(self, case_id: str) -> int:
        """
        Get the next turn number for a case.

        Args:
            case_id: The case identifier

        Returns:
            Next turn number (1 if no history exists)
        """
        conn = self._get_connection()
        cursor = conn.execute(
            "SELECT MAX(turn_number) FROM conversation_history WHERE case_id = ?",
            (case_id,)
        )
        result = cursor.fetchone()[0]
        return (result or 0) + 1

    def save_interaction(
        self,
        case_id: str,
        user_id: str,
        question: str,
        answer: str
    ) -> int:
        """
        Save a Q&A interaction to the database.

        Args:
            case_id: The case identifier
            user_id: The lawyer identifier
            question: User's query
            answer: LLM's response

        Returns:
            The turn number assigned to this interaction
        """
        turn_number = self.get_next_turn_number(case_id)
        timestamp = datetime.utcnow().isoformat() + "Z"

        conn = self._get_connection()
        conn.execute(
            """
            INSERT INTO conversation_history
            (case_id, user_id, turn_number, question, answer, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (case_id, user_id, turn_number, question, answer, timestamp)
        )
        conn.commit()

        logger.info(f"Saved turn {turn_number} for case '{case_id}'")
        return turn_number

    def get_history(
        self,
        case_id: str,
        limit: int = 15
    ) -> List[Tuple[int, str, str]]:
        """
        Get the last N Q&A pairs for a case.

        Implements sliding window: if 20 turns exist and limit=15,
        returns turns 6-20 (the most recent 15).

        Args:
            case_id: The case identifier
            limit: Maximum number of Q&A pairs to return (default 15)

        Returns:
            List of tuples: [(turn_number, question, answer), ...]
            Ordered from oldest to newest within the window.
        """
        conn = self._get_connection()
        cursor = conn.execute(
            """
            SELECT turn_number, question, answer
            FROM conversation_history
            WHERE case_id = ?
            ORDER BY turn_number DESC
            LIMIT ?
            """,
            (case_id, limit)
        )
        results = cursor.fetchall()

        # Reverse to get chronological order (oldest first within window)
        return list(reversed(results))

    def build_history_prompt(self, case_id: str, limit: int = 15) -> str:
        """
        Build formatted conversation history string for LLM prompt.

        Args:
            case_id: The case identifier
            limit: Maximum number of Q&A pairs to include

        Returns:
            Formatted string with numbered Q&A pairs, or empty message if no history
        """
        history = self.get_history(case_id, limit)

        if not history:
            return "No prior conversations in this case."

        # Build numbered format
        lines = []
        for turn_number, question, answer in history:
            # Truncate long answers to ~200 words for context efficiency
            answer_words = answer.split()
            if len(answer_words) > 200:
                answer_truncated = " ".join(answer_words[:200]) + "..."
            else:
                answer_truncated = answer

            lines.append(f"[{turn_number}] Q: {question}")
            lines.append(f"    A: {answer_truncated}")
            lines.append("")  # Empty line between pairs

        return "\n".join(lines).strip()

    def get_history_count(self, case_id: str) -> int:
        """
        Get total number of Q&A pairs for a case.

        Args:
            case_id: The case identifier

        Returns:
            Number of conversation turns
        """
        conn = self._get_connection()
        cursor = conn.execute(
            "SELECT COUNT(*) FROM conversation_history WHERE case_id = ?",
            (case_id,)
        )
        return cursor.fetchone()[0]

    def delete_case_history(self, case_id: str) -> int:
        """
        Delete all history for a case.

        Args:
            case_id: The case identifier

        Returns:
            Number of rows deleted
        """
        conn = self._get_connection()
        cursor = conn.execute(
            "DELETE FROM conversation_history WHERE case_id = ?",
            (case_id,)
        )
        conn.commit()
        deleted = cursor.rowcount

        logger.info(f"Deleted {deleted} turns for case '{case_id}'")
        return deleted

    def get_all_cases_for_user(self, user_id: str) -> List[str]:
        """
        Get all case IDs for a user.

        Args:
            user_id: The lawyer identifier

        Returns:
            List of case IDs
        """
        conn = self._get_connection()
        cursor = conn.execute(
            "SELECT DISTINCT case_id FROM conversation_history WHERE user_id = ?",
            (user_id,)
        )
        return [row[0] for row in cursor.fetchall()]


# Module-level instance for convenience
_default_manager: Optional[HistoryManager] = None


def get_history_manager(db_path: str = DEFAULT_DB_PATH) -> HistoryManager:
    """
    Get or create the default HistoryManager instance.

    Args:
        db_path: Path to SQLite database file

    Returns:
        HistoryManager instance
    """
    global _default_manager
    if _default_manager is None or _default_manager.db_path != db_path:
        _default_manager = HistoryManager(db_path)
    return _default_manager
