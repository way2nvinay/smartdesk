"""Build the knowledge-base index: kb/**/*.md -> chunks -> embeddings -> Chroma.

Run:  python -m smartdesk.ingest
"""
from pathlib import Path

from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from smartdesk.config import CHROMA_DIR, EMBED_MODEL, KB_DIR

COLLECTION = "smartdesk_kb"  # Chroma needs 3 to 512 characters, letters, digits, dots, dashes or underscores


def load_chunks(kb_dir: str = KB_DIR):
    """Split each Markdown file by heading, then by size. Headings are kept in the text."""
    header_split = MarkdownHeaderTextSplitter(
        headers_to_split_on=[("#", "h1"), ("##", "h2")],
        strip_headers=False,
    )
    size_split = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)

    chunks = []
    for path in sorted(Path(kb_dir).rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for section in header_split.split_text(text):
            for piece in size_split.split_documents([section]):
                piece.metadata["source"] = path.name
                piece.metadata["category"] = path.parent.name  # "it" or "hr"
                chunks.append(piece)
    return chunks


def get_store() -> Chroma:
    return Chroma(
        collection_name=COLLECTION,
        embedding_function=OpenAIEmbeddings(model=EMBED_MODEL),
        persist_directory=CHROMA_DIR,
        collection_metadata={"hnsw:space": "cosine"},  # scores become cosine similarity
    )


def build_index() -> int:
    """Rebuild the index from scratch. Returns the number of chunks indexed."""
    store = get_store()
    old_ids = store.get()["ids"]
    if old_ids:
        store.delete(ids=old_ids)
    chunks = load_chunks()
    store.add_documents(chunks)
    return len(chunks)


if __name__ == "__main__":
    print(f"Indexed {build_index()} chunks")
