"""
EUR-Lex HTML Processor for RAG System

Architecture:
1. HTML → Structured Sections (BeautifulSoup)
2. Sections → Markdown with preserved structure (smart table handling)
3. Markdown → Semantic Chunks with relationships
4. Chunks → ChromaDB with rich metadata

Key Features:
- Distinguishes Layout Tables (flatten) vs Data Tables (preserve as markdown)
- Preserves document hierarchy: Title → Preamble → Articles → Annexes
- Maintains parent-child relationships for retrieval
- CELEX-aware metadata extraction
- Handles address blocks, footnotes, nested tables

Author: Corpus Legal AI Pipeline
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple
from pathlib import Path

from bs4 import BeautifulSoup, Tag, NavigableString
import html

logger = logging.getLogger(__name__)


# =============================================================================
# CONFIGURATION
# =============================================================================

class TableType(Enum):
    """Table classification for processing strategy."""
    LAYOUT = "layout"       # Flatten to text (recitals, citations)
    DATA = "data"           # Preserve as markdown table
    ADDRESS = "address"     # Join lines with newlines
    NESTED = "nested"       # Contains sub-tables, recursive processing


@dataclass
class EURLexConfig:
    """Configuration for EUR-Lex HTML processing."""
    
    # Structural section IDs (prefixes)
    SECTION_PREFIXES = {
        "title": "tit_",
        "preamble": "pbl_",
        "citation": "cit_",
        "recital": "rct_",
        "enacting": "enc_",
        "article": "art_",
        "annex": "anx_",
        "final": "fnp_",
    }
    
    # CSS classes for metadata extraction
    METADATA_CLASSES = {
        "doc_title": "oj-doc-ti",
        "doc_date": "oj-hd-date",
        "oj_ref": "oj-hd-oj",
        "article_title": "oj-ti-art",
        "address": "oj-addr",
        "signatory": "oj-signatory",
        "note": "oj-note",
        "note_tag": "oj-note-tag",
        "table_header": "oj-tbl-hdr",
        "table_text": "oj-tbl-txt",
        "group_title": "oj-ti-grseq-1",
    }
    
    # Table classification rules
    DATA_TABLE_INDICATORS = ["oj-table", "oj-tbl-hdr", "oj-tbl-txt"]
    LAYOUT_CONTEXTS = ["pbl_", "cit_", "rct_"]  # Tables in these sections are layout
    ADDRESS_INDICATOR = "oj-addr"
    
    # Layout table signature: width="100%" border="0" + narrow first column
    LAYOUT_TABLE_SIGNATURE = {
        "width": "100%",
        "border": "0",
        "cellspacing": "0",
    }


@dataclass
class DocumentSection:
    """Represents a logical section of an EUR-Lex document."""
    section_id: str
    section_type: str  # title, preamble, article, annex, etc.
    title: Optional[str] = None
    content_markdown: str = ""
    content_text: str = ""  # Plain text fallback
    parent_id: Optional[str] = None
    children: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    order: int = 0  # Position in document
    

@dataclass  
class ProcessedDocument:
    """Complete processed EUR-Lex document."""
    filename: str
    celex_id: Optional[str] = None
    title: str = ""
    date: str = ""
    oj_reference: str = ""
    document_type: str = ""  # Regulation, Decision, Directive
    sections: List[DocumentSection] = field(default_factory=list)
    footnotes: Dict[str, str] = field(default_factory=dict)
    raw_metadata: Dict[str, Any] = field(default_factory=dict)
    
    def get_section_by_id(self, section_id: str) -> Optional[DocumentSection]:
        """Find section by ID."""
        for section in self.sections:
            if section.section_id == section_id:
                return section
        return None
    
    def get_sections_by_type(self, section_type: str) -> List[DocumentSection]:
        """Get all sections of a given type."""
        return [s for s in self.sections if s.section_type == section_type]


# =============================================================================
# TABLE PROCESSING
# =============================================================================

class TableProcessor:
    """Handles different table types in EUR-Lex documents."""
    
    def __init__(self, config: EURLexConfig = None):
        self.config = config or EURLexConfig()
    
    def classify_table(self, table: Tag, context_id: str = "") -> TableType:
        """
        Classify a table based on its structure and context.
        
        Rules:
        1. If contains oj-addr class → ADDRESS
        2. If has oj-table class or oj-tbl-* classes → DATA  
        3. If in layout context (recital/citation) with 4%/96% cols → LAYOUT
        4. If has nested tables → NESTED
        5. Default: Check column structure
        """
        # Check for address blocks
        if table.find(class_=self.config.ADDRESS_INDICATOR):
            return TableType.ADDRESS
        
        # Check for data table indicators
        table_classes = table.get("class", [])
        if isinstance(table_classes, str):
            table_classes = table_classes.split()
        
        for indicator in self.config.DATA_TABLE_INDICATORS:
            if indicator in table_classes:
                return TableType.DATA
            # Check children too
            if table.find(class_=indicator):
                return TableType.DATA
        
        # Check for nested tables
        nested_tables = table.find_all("table", recursive=True)
        if len(nested_tables) > 1:  # More than self
            return TableType.NESTED
        
        # Check layout context
        for ctx in self.config.LAYOUT_CONTEXTS:
            if ctx in context_id:
                # Verify layout signature
                if self._has_layout_signature(table):
                    return TableType.LAYOUT
        
        # Check column structure for layout pattern (4%/96% or similar)
        cols = table.find_all("col")
        if len(cols) == 2:
            widths = [col.get("width", "") for col in cols]
            if any("4%" in w or "5%" in w for w in widths):
                return TableType.LAYOUT
        
        # Default to data if has headers
        if table.find("th") or table.find(class_="oj-tbl-hdr"):
            return TableType.DATA
        
        # Final fallback
        return TableType.LAYOUT
    
    def _has_layout_signature(self, table: Tag) -> bool:
        """Check if table has layout table signature."""
        sig = self.config.LAYOUT_TABLE_SIGNATURE
        return (
            table.get("width") == sig["width"] and
            table.get("border") == sig["border"] and
            table.get("cellspacing") == sig["cellspacing"]
        )
    
    def process_table(self, table: Tag, context_id: str = "") -> str:
        """Process table based on its type."""
        table_type = self.classify_table(table, context_id)
        
        if table_type == TableType.ADDRESS:
            return self._process_address_table(table)
        elif table_type == TableType.DATA:
            return self._process_data_table(table)
        elif table_type == TableType.NESTED:
            return self._process_nested_table(table, context_id)
        else:  # LAYOUT
            return self._process_layout_table(table)
    
    def _process_layout_table(self, table: Tag) -> str:
        """
        Flatten layout table to text.
        Combines index column (1), (a), etc. with content column.
        """
        lines = []
        rows = table.find_all("tr", recursive=False)
        if not rows:
            tbody = table.find("tbody")
            rows = tbody.find_all("tr", recursive=False) if tbody else []
        
        for row in rows:
            cells = row.find_all(["td", "th"], recursive=False)
            if len(cells) >= 2:
                # First cell: index, Second cell: content
                index_text = self._extract_text(cells[0]).strip()
                content_text = self._extract_text(cells[1]).strip()
                
                # Handle nested tables in content cell
                nested_table = cells[1].find("table")
                if nested_table:
                    nested_content = self.process_table(nested_table, "")
                    content_text = nested_content
                
                if index_text and content_text:
                    lines.append(f"{index_text} {content_text}")
                elif content_text:
                    lines.append(content_text)
            elif len(cells) == 1:
                lines.append(self._extract_text(cells[0]).strip())
        
        return "\n".join(filter(None, lines))
    
    def _process_data_table(self, table: Tag) -> str:
        """
        Convert data table to markdown format.
        Handles headers, alignment, and complex cells.
        """
        rows = table.find_all("tr")
        if not rows:
            return ""
        
        # Extract all rows
        matrix = []
        headers = []
        
        for row_idx, row in enumerate(rows):
            cells = row.find_all(["td", "th"])
            row_data = []
            
            for cell in cells:
                cell_text = self._extract_text(cell).strip()
                cell_text = cell_text.replace("|", "\\|")  # Escape pipes
                cell_text = cell_text.replace("\n", " ")   # Single line
                row_data.append(cell_text)
            
            # First row with th or oj-tbl-hdr is header
            is_header = (
                row.find("th") is not None or
                row.find(class_="oj-tbl-hdr") is not None or
                "oj-tbl-hdr" in (row.get("class") or [])
            )
            
            if is_header and not headers:
                headers = row_data
            else:
                matrix.append(row_data)
        
        if not headers and matrix:
            headers = matrix.pop(0)
        
        if not headers:
            return ""
        
        # Build markdown table
        md_lines = []
        
        # Header row
        md_lines.append("| " + " | ".join(headers) + " |")
        
        # Separator
        md_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        
        # Data rows (pad if needed)
        for row in matrix:
            while len(row) < len(headers):
                row.append("")
            md_lines.append("| " + " | ".join(row[:len(headers)]) + " |")
        
        return "\n".join(md_lines)
    
    def _process_address_table(self, table: Tag) -> str:
        """
        Process address block - join lines with newlines.
        """
        addr_elements = table.find_all(class_=self.config.ADDRESS_INDICATOR)
        lines = []
        
        for elem in addr_elements:
            text = self._extract_text(elem).strip()
            if text:
                lines.append(text)
        
        return "\n".join(lines)
    
    def _process_nested_table(self, table: Tag, context_id: str) -> str:
        """
        Process table with nested tables recursively.
        """
        # Process innermost tables first
        inner_tables = table.find_all("table", recursive=True)
        
        # Create a copy to work with
        table_copy = BeautifulSoup(str(table), 'html.parser').find("table")
        
        # Process from innermost to outermost
        for inner in reversed(inner_tables):
            if inner == table_copy:
                continue
            inner_result = self.process_table(inner, context_id)
            # Replace inner table with processed text
            inner_in_copy = table_copy.find("table")
            if inner_in_copy:
                inner_in_copy.replace_with(inner_result)
        
        # Now process the outer table (should be simpler now)
        return self._process_layout_table(table_copy) if table_copy else ""
    
    def _extract_text(self, element: Tag) -> str:
        """Extract clean text from element, handling nested structures."""
        if element is None:
            return ""
        
        texts = []
        for child in element.descendants:
            if isinstance(child, NavigableString):
                text = str(child).strip()
                if text:
                    texts.append(text)
        
        return " ".join(texts)


# =============================================================================
# HTML PARSER
# =============================================================================

class EURLexHTMLParser:
    """
    Main parser for EUR-Lex HTML documents.
    
    Extracts structure, converts to markdown, preserves relationships.
    """
    
    def __init__(self, config: EURLexConfig = None):
        self.config = config or EURLexConfig()
        self.table_processor = TableProcessor(self.config)
    
    def parse(self, html_content: str, filename: str = "") -> ProcessedDocument:
        """
        Parse EUR-Lex HTML into structured document.
        
        Args:
            html_content: Raw HTML string
            filename: Source filename for metadata
            
        Returns:
            ProcessedDocument with all sections and metadata
        """
        soup = BeautifulSoup(html_content, 'html.parser')
        
        doc = ProcessedDocument(filename=filename)
        
        # Extract CELEX from filename if available
        doc.celex_id = self._extract_celex_from_filename(filename)
        
        # Extract header metadata
        self._extract_header_metadata(soup, doc)
        
        # Extract footnotes first (needed for inline reference resolution)
        doc.footnotes = self._extract_footnotes(soup)
        
        # Find main container
        container = soup.find("div", class_="eli-container")
        if not container:
            # Fallback: legacy format
            container = soup.find(id="TexteOnly") or soup.body
        
        if container:
            self._process_container(container, doc)
        
        return doc
    
    def _extract_celex_from_filename(self, filename: str) -> Optional[str]:
        """Extract CELEX ID from filename."""
        # Pattern: L_2010296EN.01001301.doc.html → derive CELEX
        # Or look for pattern like 32010R1027
        celex_pattern = re.compile(r'(\d{5}[A-Z]\d{4}(?:\([0-9]{2}\))?)')
        match = celex_pattern.search(filename)
        if match:
            return match.group(1)
        
        # Try to construct from L_YYYYNNN pattern
        l_pattern = re.compile(r'L_(\d{4})(\d{3})')
        l_match = l_pattern.search(filename)
        if l_match:
            year = l_match.group(1)
            num = l_match.group(2)
            # Return partial identifier
            return f"3{year}L{num}"
        
        return None
    
    def _extract_header_metadata(self, soup: BeautifulSoup, doc: ProcessedDocument):
        """Extract metadata from document header."""
        # Date
        date_elem = soup.find(class_=self.config.METADATA_CLASSES["doc_date"])
        if date_elem:
            doc.date = self._clean_text(date_elem.get_text())
        
        # OJ Reference
        oj_elem = soup.find(class_=self.config.METADATA_CLASSES["oj_ref"])
        if oj_elem:
            doc.oj_reference = self._clean_text(oj_elem.get_text())
        
        # Title (from tit_1 or first oj-doc-ti)
        title_div = soup.find(id="tit_1")
        if title_div:
            title_parts = []
            for ti in title_div.find_all(class_=self.config.METADATA_CLASSES["doc_title"]):
                title_parts.append(self._clean_text(ti.get_text()))
            doc.title = " ".join(title_parts)
            
            # Detect document type
            title_lower = doc.title.lower()
            if "regulation" in title_lower:
                doc.document_type = "Regulation"
            elif "decision" in title_lower:
                doc.document_type = "Decision"
            elif "directive" in title_lower:
                doc.document_type = "Directive"
    
    def _extract_footnotes(self, soup: BeautifulSoup) -> Dict[str, str]:
        """Extract footnotes for inline resolution."""
        footnotes = {}
        
        for note in soup.find_all(class_=self.config.METADATA_CLASSES["note"]):
            # Find the note reference (1), (2), etc.
            anchor = note.find("a", id=lambda x: x and x.startswith("ntr"))
            if anchor:
                note_id = anchor.get_text().strip()
                note_text = self._clean_text(note.get_text())
                # Remove the reference number from text
                note_text = re.sub(r'^\s*\(\d+\)\s*', '', note_text)
                footnotes[note_id] = note_text
        
        return footnotes
    
    def _process_container(self, container: Tag, doc: ProcessedDocument):
        """Process main document container."""
        section_order = 0
        
        # Process each major section
        for section_type, prefix in self.config.SECTION_PREFIXES.items():
            sections = container.find_all(id=lambda x: x and x.startswith(prefix))
            
            for elem in sections:
                section = self._process_section(elem, section_type, section_order)
                if section:
                    doc.sections.append(section)
                    section_order += 1
    
    def _process_section(self, elem: Tag, section_type: str, order: int) -> Optional[DocumentSection]:
        """Process a single document section."""
        section_id = elem.get("id", f"unknown_{order}")
        
        section = DocumentSection(
            section_id=section_id,
            section_type=section_type,
            order=order,
        )
        
        # Extract title if present
        title_elem = elem.find(class_=self.config.METADATA_CLASSES["article_title"])
        if title_elem:
            section.title = self._clean_text(title_elem.get_text())
        
        # Also check for group titles
        group_title = elem.find(class_=self.config.METADATA_CLASSES["group_title"])
        if group_title and not section.title:
            section.title = self._clean_text(group_title.get_text())
        
        # Convert content to markdown
        section.content_markdown = self._element_to_markdown(elem, section_id)
        section.content_text = self._clean_text(elem.get_text())
        
        # Track children (nested sections)
        child_divs = elem.find_all("div", class_="eli-subdivision", recursive=False)
        for child in child_divs:
            child_id = child.get("id")
            if child_id:
                section.children.append(child_id)
        
        return section
    
    def _element_to_markdown(self, elem: Tag, context_id: str = "") -> str:
        """
        Convert HTML element to markdown, handling special cases.
        """
        parts = []
        
        for child in elem.children:
            if isinstance(child, NavigableString):
                text = str(child).strip()
                if text:
                    parts.append(text)
            elif isinstance(child, Tag):
                if child.name == "table":
                    # Process table based on type
                    table_md = self.table_processor.process_table(child, context_id)
                    if table_md:
                        parts.append(table_md)
                elif child.name == "p":
                    p_class = child.get("class", [])
                    if isinstance(p_class, str):
                        p_class = p_class.split()
                    
                    text = self._clean_text(child.get_text())
                    
                    # Handle special paragraph types
                    if "oj-ti-art" in p_class:
                        parts.append(f"## {text}")
                    elif "oj-ti-grseq-1" in p_class:
                        parts.append(f"### {text}")
                    elif "oj-doc-ti" in p_class:
                        parts.append(f"# {text}")
                    elif "oj-normal" in p_class:
                        parts.append(text)
                    elif "oj-addr" in p_class:
                        parts.append(text)
                    else:
                        parts.append(text)
                elif child.name == "div":
                    # Recurse into subdivisions
                    child_id = child.get("id", context_id)
                    child_md = self._element_to_markdown(child, child_id)
                    if child_md:
                        parts.append(child_md)
                elif child.name == "span":
                    # Handle inline formatting
                    span_class = child.get("class", [])
                    if isinstance(span_class, str):
                        span_class = span_class.split()
                    
                    text = self._clean_text(child.get_text())
                    if "oj-italic" in span_class:
                        parts.append(f"*{text}*")
                    elif "oj-bold" in span_class:
                        parts.append(f"**{text}**")
                    else:
                        parts.append(text)
                elif child.name == "a":
                    # Handle links and footnote references
                    href = child.get("href", "")
                    text = self._clean_text(child.get_text())
                    if href.startswith("#"):
                        # Internal footnote reference
                        parts.append(f"[{text}]")
                    elif href:
                        parts.append(f"[{text}]({href})")
                    else:
                        parts.append(text)
                elif child.name == "hr":
                    parts.append("---")
                elif child.name in ["ul", "ol"]:
                    list_items = child.find_all("li")
                    for i, li in enumerate(list_items):
                        prefix = f"{i+1}." if child.name == "ol" else "-"
                        parts.append(f"{prefix} {self._clean_text(li.get_text())}")
        
        return "\n\n".join(filter(None, parts))
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text."""
        if not text:
            return ""
        
        # Decode HTML entities
        text = html.unescape(text)
        
        # Fix encoding issues (common in EUR-Lex)
        text = text.replace("Â", " ")  # Non-breaking space artifact
        text = text.replace("\xa0", " ")  # Actual non-breaking space
        text = text.replace("â€˜", "'")  # Smart quotes
        text = text.replace("â€™", "'")
        text = text.replace("â€œ", '"')
        text = text.replace("â€", '"')
        
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)
        
        return text.strip()


# =============================================================================
# CHUNKING STRATEGY
# =============================================================================

@dataclass
class DocumentChunk:
    """A single chunk ready for embedding."""
    chunk_id: str
    content: str
    content_type: str  # markdown or text
    
    # Metadata for retrieval
    doc_id: str
    celex_id: Optional[str]
    section_id: str
    section_type: str
    section_title: Optional[str]
    
    # Relationships
    parent_section: Optional[str]
    sibling_sections: List[str]
    
    # Position
    chunk_index: int
    total_chunks_in_section: int
    document_order: int
    
    # Additional metadata
    source_filename: str
    document_title: str
    document_type: str
    document_date: str
    oj_reference: str


class SemanticChunker:
    """
    Creates semantic chunks from processed documents.
    
    Strategy:
    1. Each Article becomes a chunk (or multiple if > max_chars)
    2. Recitals are grouped (they're usually short)
    3. Annexes are chunked by sub-sections or tables
    4. Preserves hierarchical relationships
    """
    
    def __init__(self, max_chunk_chars: int = 2000, min_chunk_chars: int = 200):
        self.max_chunk_chars = max_chunk_chars
        self.min_chunk_chars = min_chunk_chars
    
    def chunk_document(self, doc: ProcessedDocument) -> List[DocumentChunk]:
        """Create semantic chunks from processed document."""
        chunks = []
        global_order = 0
        
        # Process sections by type with different strategies
        for section in doc.sections:
            section_chunks = self._chunk_section(section, doc, global_order)
            chunks.extend(section_chunks)
            global_order += len(section_chunks)
        
        return chunks
    
    def _chunk_section(
        self, 
        section: DocumentSection, 
        doc: ProcessedDocument,
        start_order: int
    ) -> List[DocumentChunk]:
        """Create chunks from a single section."""
        chunks = []
        
        content = section.content_markdown or section.content_text
        if not content.strip():
            return chunks
        
        # Determine chunking strategy by section type
        if section.section_type in ["article"]:
            # Articles: prefer keeping whole, split only if too large
            chunks = self._chunk_article(section, doc, start_order)
        elif section.section_type in ["recital", "citation"]:
            # Recitals/Citations: can group small ones together
            chunks = self._chunk_recital(section, doc, start_order)
        elif section.section_type in ["annex"]:
            # Annexes: split by sub-sections and tables
            chunks = self._chunk_annex(section, doc, start_order)
        else:
            # Default: simple splitting
            chunks = self._chunk_generic(section, doc, start_order)
        
        return chunks
    
    def _chunk_article(
        self, 
        section: DocumentSection, 
        doc: ProcessedDocument,
        start_order: int
    ) -> List[DocumentChunk]:
        """Chunk an article - prefer keeping whole."""
        chunks = []
        content = section.content_markdown
        
        # Add context header
        header = f"## {section.title}\n\n" if section.title else ""
        full_content = header + content
        
        if len(full_content) <= self.max_chunk_chars:
            # Keep as single chunk
            chunk = self._create_chunk(
                content=full_content,
                section=section,
                doc=doc,
                chunk_index=0,
                total_chunks=1,
                document_order=start_order
            )
            chunks.append(chunk)
        else:
            # Split into multiple chunks with overlap
            text_chunks = self._split_text(full_content)
            for i, text in enumerate(text_chunks):
                chunk = self._create_chunk(
                    content=text,
                    section=section,
                    doc=doc,
                    chunk_index=i,
                    total_chunks=len(text_chunks),
                    document_order=start_order + i
                )
                chunks.append(chunk)
        
        return chunks
    
    def _chunk_recital(
        self, 
        section: DocumentSection, 
        doc: ProcessedDocument,
        start_order: int
    ) -> List[DocumentChunk]:
        """Chunk recitals - include context."""
        content = section.content_markdown
        
        # Add recital number as context
        recital_num = section.section_id.replace("rct_", "")
        header = f"Recital ({recital_num}): "
        full_content = header + content
        
        chunk = self._create_chunk(
            content=full_content,
            section=section,
            doc=doc,
            chunk_index=0,
            total_chunks=1,
            document_order=start_order
        )
        return [chunk]
    
    def _chunk_annex(
        self, 
        section: DocumentSection, 
        doc: ProcessedDocument,
        start_order: int
    ) -> List[DocumentChunk]:
        """Chunk annexes - preserve tables as units."""
        chunks = []
        content = section.content_markdown
        
        # Split on markdown tables (keep tables intact)
        parts = self._split_preserving_tables(content)
        
        for i, part in enumerate(parts):
            if len(part.strip()) < self.min_chunk_chars and chunks:
                # Merge small parts with previous
                chunks[-1] = DocumentChunk(
                    **{**chunks[-1].__dict__, 
                       'content': chunks[-1].content + "\n\n" + part}
                )
            else:
                chunk = self._create_chunk(
                    content=part,
                    section=section,
                    doc=doc,
                    chunk_index=i,
                    total_chunks=len(parts),
                    document_order=start_order + len(chunks)
                )
                chunks.append(chunk)
        
        return chunks
    
    def _chunk_generic(
        self, 
        section: DocumentSection, 
        doc: ProcessedDocument,
        start_order: int
    ) -> List[DocumentChunk]:
        """Generic chunking for other section types."""
        content = section.content_markdown or section.content_text
        
        if len(content) <= self.max_chunk_chars:
            chunk = self._create_chunk(
                content=content,
                section=section,
                doc=doc,
                chunk_index=0,
                total_chunks=1,
                document_order=start_order
            )
            return [chunk]
        
        text_chunks = self._split_text(content)
        return [
            self._create_chunk(
                content=text,
                section=section,
                doc=doc,
                chunk_index=i,
                total_chunks=len(text_chunks),
                document_order=start_order + i
            )
            for i, text in enumerate(text_chunks)
        ]
    
    def _split_text(self, text: str, overlap: int = 200) -> List[str]:
        """Split text into chunks with overlap."""
        if len(text) <= self.max_chunk_chars:
            return [text]
        
        chunks = []
        start = 0
        
        while start < len(text):
            end = start + self.max_chunk_chars
            
            # Try to break at paragraph or sentence
            if end < len(text):
                # Look for paragraph break
                para_break = text.rfind("\n\n", start, end)
                if para_break > start + self.min_chunk_chars:
                    end = para_break
                else:
                    # Look for sentence break
                    sent_break = max(
                        text.rfind(". ", start, end),
                        text.rfind(".\n", start, end)
                    )
                    if sent_break > start + self.min_chunk_chars:
                        end = sent_break + 1
            
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            
            start = max(start + 1, end - overlap)
        
        return chunks
    
    def _split_preserving_tables(self, content: str) -> List[str]:
        """Split content while keeping markdown tables intact."""
        parts = []
        current = []
        in_table = False
        
        for line in content.split("\n"):
            is_table_line = line.strip().startswith("|") or line.strip().startswith("| ")
            
            if is_table_line and not in_table:
                # Start of table - save current content
                if current:
                    parts.append("\n".join(current))
                    current = []
                in_table = True
            elif not is_table_line and in_table:
                # End of table
                parts.append("\n".join(current))
                current = []
                in_table = False
            
            current.append(line)
        
        if current:
            parts.append("\n".join(current))
        
        return [p for p in parts if p.strip()]
    
    def _create_chunk(
        self,
        content: str,
        section: DocumentSection,
        doc: ProcessedDocument,
        chunk_index: int,
        total_chunks: int,
        document_order: int
    ) -> DocumentChunk:
        """Create a DocumentChunk with full metadata."""
        import uuid
        
        # Get sibling sections
        siblings = []
        for s in doc.sections:
            if s.section_type == section.section_type and s.section_id != section.section_id:
                siblings.append(s.section_id)
        
        return DocumentChunk(
            chunk_id=uuid.uuid4().hex[:16],
            content=content,
            content_type="markdown",
            doc_id=doc.celex_id or doc.filename,
            celex_id=doc.celex_id,
            section_id=section.section_id,
            section_type=section.section_type,
            section_title=section.title,
            parent_section=section.parent_id,
            sibling_sections=siblings[:5],  # Limit to avoid huge metadata
            chunk_index=chunk_index,
            total_chunks_in_section=total_chunks,
            document_order=document_order,
            source_filename=doc.filename,
            document_title=doc.title,
            document_type=doc.document_type,
            document_date=doc.date,
            oj_reference=doc.oj_reference,
        )


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "EURLexConfig",
    "EURLexHTMLParser",
    "ProcessedDocument",
    "DocumentSection",
    "DocumentChunk",
    "SemanticChunker",
    "TableProcessor",
    "TableType",
]
