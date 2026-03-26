"""
Long-term memory — persistent store for preferences, contacts, and org knowledge.

Uses ChromaDB for vector-based retrieval and persistent storage.
"""

from __future__ import annotations

import logging
from typing import Any

import chromadb
from chromadb.utils import embedding_functions

from config import settings

logger = logging.getLogger(__name__)


class LongTermMemory:
    """
    Persistent memory with categorized storage and vector-based retrieval.

    Uses ChromaDB to store:
      - preferences: User tone, sign-off style, response templates
      - contacts: Relationship context, preferred names, communication style
      - org_knowledge: Team structure, project names, recurring meetings
    """

    PREFERENCES = "preferences"
    CONTACTS = "contacts"
    ORG_KNOWLEDGE = "org_knowledge"

    def __init__(self) -> None:
        # Initialize the persistent client
        self.client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
        
        # We use a default embedding function (all-MiniLM-L6-v2) for local processing
        self.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
        
        # Get or create the main collection
        self.collection = self.client.get_or_create_collection(
            name=settings.chroma_collection,
            embedding_function=self.embedding_fn
        )
        
        logger.info(f"[Memory] Initialized ChromaDB at {settings.chroma_persist_dir}")

    def store(
        self,
        category: str,
        key: str,
        content: str,
        metadata: dict[str, str] | None = None,
    ) -> None:
        """
        Store a piece of knowledge in the specified category.

        Args:
            category: One of PREFERENCES, CONTACTS, ORG_KNOWLEDGE.
            key: Unique identifier (e.g., contact email, preference name).
            content: The text content to store.
            metadata: Optional metadata for filtering.
        """
        # Combine key and category for a unique ID in the collection
        doc_id = f"{category}_{key}"
        
        # Ensure metadata includes the category for filtering later
        final_metadata = metadata or {}
        final_metadata["category"] = category
        final_metadata["key"] = key

        self.collection.upsert(
            ids=[doc_id],
            documents=[content],
            metadatas=[final_metadata]
        )
        logger.debug(f"[Memory] Stored '{key}' in {category}")

    def get_contact_rules(self, sender_email: str) -> list[dict[str, Any]]:
        """
        Exact lookup for all learned preferences for a specific contact.

        Uses metadata filtering instead of semantic search — contact email
        addresses aren't semantically meaningful for vector similarity.
        """
        result = self.collection.get(
            where={"$and": [{"category": self.PREFERENCES}, {"contact": sender_email}]}
        )
        if not result["ids"]:
            return []
        return [
            {"id": result["metadatas"][i].get("key", result["ids"][i]),
             "content": result["documents"][i],
             "metadata": result["metadatas"][i]}
            for i in range(len(result["ids"]))
        ]

    def get_contact(self, email: str) -> dict[str, Any] | None:
        """
        Exact lookup for a contact by email address.

        Bypasses semantic search — email addresses aren't semantically
        meaningful for vector similarity.
        """
        doc_id = f"{self.CONTACTS}_{email}"
        result = self.collection.get(ids=[doc_id])
        if result["ids"]:
            return {
                "id": email,
                "content": result["documents"][0],
                "metadata": result["metadatas"][0],
            }
        return None

    def recall(
        self,
        category: str,
        query: str,
        n_results: int = 3,
    ) -> list[dict[str, Any]]:
        """
        Retrieve the most relevant memories for a query using semantic search.

        Args:
            category: Which category to search (filters by metadata).
            query: Natural language query.
            n_results: Max results to return.

        Returns:
            List of dicts with 'id', 'content', and 'metadata' keys.
        """
        try:
            # Cap n_results to the actual number of docs in this category to
            # avoid a ChromaDB error when the filtered set is smaller than requested.
            available = self.collection.get(where={"category": category})
            actual_n = min(n_results, len(available["ids"]))
            if actual_n == 0:
                return []

            results = self.collection.query(
                query_texts=[query],
                n_results=actual_n,
                where={"category": category}
            )
            
            # Format the results into a clean list of dicts
            formatted = []
            if results["ids"] and results["ids"][0]:
                for i in range(len(results["ids"][0])):
                    formatted.append({
                        "id": results["metadatas"][0][i].get("key", results["ids"][0][i]),
                        "content": results["documents"][0][i],
                        "metadata": results["metadatas"][0][i],
                        "distance": results["distances"][0][i] if "distances" in results else None
                    })
            
            return formatted
        except Exception as e:
            logger.error(f"[Memory] Recall failed: {e}")
            return []

    def seed_defaults(self) -> None:
        """Populate with sample data for development/testing."""
        # Check if we already have data to avoid duplicate seeding
        if self.collection.count() > 0:
            logger.info("[Memory] Skipping seeding - collection already contains data")
            return

        self.store(
            self.PREFERENCES,
            "tone",
            "User prefers professional but friendly tone. Uses first names.",
        )
        self.store(
            self.PREFERENCES,
            "sign_off",
            "User typically signs off with 'Best,' followed by their first name.",
        )
        self.store(
            self.CONTACTS,
            "cto@company.com",
            "CTO of the company. Direct manager. Prefers concise, data-driven replies.",
            {"name": "Alex Chen", "role": "CTO", "relationship": "manager"},
        )
        self.store(
            self.CONTACTS,
            "pm@company.com",
            "Product manager on the dashboard project. Collaborative, detail-oriented.",
            {"name": "Sarah Kim", "role": "PM", "relationship": "teammate"},
        )
        self.store(
            self.ORG_KNOWLEDGE,
            "standup",
            "Weekly standup is every Wednesday at 10am. Covers sprint progress.",
        )
        self.store(
            self.ORG_KNOWLEDGE,
            "board_meeting",
            "Board meetings quarterly. Next is end of Q4. CTO presents tech strategy.",
        )
        logger.info("[Memory] Seeded default long-term memories into ChromaDB")


# Module-level singleton — avoids loading the embedding model multiple times.
_instance: LongTermMemory | None = None


def get_memory() -> LongTermMemory:
    global _instance
    if _instance is None:
        _instance = LongTermMemory()
        _instance.seed_defaults()
    return _instance
