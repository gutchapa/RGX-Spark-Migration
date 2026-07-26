#!/usr/bin/env python3
"""
Pi RAG Indexer — scans directories, chunks files, stores embeddings in ChromaDB.
Incremental: only re-indexes files whose mtime has changed.
"""
import os
import sys
import json
import hashlib
import time
from pathlib import Path

CHROMA_DB_DIR = os.path.expanduser("~/.agent-collab/rag-db")
INDEX_STATE = os.path.join(CHROMA_DB_DIR, ".index_state.json")
CHUNK_SIZE = 500  # chars per chunk
CHUNK_OVERLAP = 50
FILE_EXTENSIONS = {".md", ".py", ".sh", ".js", ".ts", ".yaml", ".yml", ".json", ".txt", ".rs", ".toml", ".cfg"}
MAX_FILE_SIZE = 512 * 1024  # skip files > 512KB
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".cache", ".backup", ".mypy_cache", ".pytest_cache",
             "venv", ".venv", ".hermes", "stirling-pdf-mcp", "snapshots", "dist", "build"}

# Defer chromadb import until needed
_chroma = None
_collection = None

def get_collection():
    global _chroma, _collection
    if _collection is not None:
        return _collection
    import chromadb
    from chromadb.utils import embedding_functions
    _chroma = chromadb
    client = chromadb.PersistentClient(path=CHROMA_DB_DIR)
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name='all-MiniLM-L6-v2')
    try:
        _collection = client.get_or_create_collection(
            name="pi-rag",
            embedding_function=ef,
            metadata={"hnsw:space": "cosine"}
        )
    except Exception:
        _collection = client.get_or_create_collection(
            name="pi-rag",
            embedding_function=ef
        )
    return _collection

def load_state():
    if os.path.exists(INDEX_STATE):
        with open(INDEX_STATE) as f:
            return json.load(f)
    return {}

def save_state(state):
    os.makedirs(os.path.dirname(INDEX_STATE), exist_ok=True)
    with open(INDEX_STATE, "w") as f:
        json.dump(state, f)

def chunk_text(text, source_path):
    """Split text into overlapping chunks with metadata."""
    chunks = []
    start = 0
    chunk_id = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        # Try to break at newline if possible
        if end < len(text):
            newline_pos = text.rfind("\n", start, end)
            if newline_pos > start + CHUNK_SIZE // 2:
                end = newline_pos
        chunk_text = text[start:end].strip()
        if chunk_text:
            rel_path = os.path.relpath(source_path, os.path.expanduser("~"))
            doc_id = hashlib.md5(f"{source_path}:{start}".encode()).hexdigest()[:12]
            chunks.append({
                "id": doc_id,
                "text": chunk_text,
                "metadata": {
                    "source": rel_path,
                    "path": source_path,
                    "chunk": chunk_id,
                    "char_start": start,
                    "char_end": end,
                }
            })
            chunk_id += 1
        start = end - CHUNK_OVERLAP if end < len(text) else len(text)
    return chunks

def scan_and_index(scan_dirs):
    state = load_state()
    collection = get_collection()
    
    all_files = []
    for sd in scan_dirs:
        sd = os.path.expanduser(sd)
        if not os.path.isdir(sd):
            continue
        for root, dirs, files in os.walk(sd):
            # Skip heavy/dependency directories
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in FILE_EXTENSIONS:
                    all_files.append(os.path.join(root, f))
    
    total = len(all_files)
    indexed = 0
    skipped = 0
    new_chunks = []
    
    for i, fpath in enumerate(all_files):
        try:
            mtime = os.path.getmtime(fpath)
            fsize = os.path.getsize(fpath)
            state_key = fpath
            
            # Skip if unchanged
            if state_key in state and state[state_key] == mtime:
                skipped += 1
                continue
            
            # Skip large files
            if fsize > MAX_FILE_SIZE:
                skipped += 1
                continue
            with open(fpath, "r", errors="ignore") as fh:
                content = fh.read()
            
            if not content.strip():
                skipped += 1
                continue
            
            chunks = chunk_text(content, fpath)
            if chunks:
                new_chunks.extend(chunks)
            
            state[state_key] = mtime
            indexed += 1
            
            if (i + 1) % 20 == 0:
                print(f"  Scanned {i+1}/{total} files...")
                
        except Exception as e:
            print(f"  Skipping {fpath}: {e}", file=sys.stderr)
    
    # Batch add to ChromaDB
    if new_chunks:
        batch_size = 100
        for i in range(0, len(new_chunks), batch_size):
            batch = new_chunks[i:i+batch_size]
            try:
                collection.add(
                    ids=[c["id"] for c in batch],
                    documents=[c["text"] for c in batch],
                    metadatas=[c["metadata"] for c in batch]
                )
            except Exception as e:
                print(f"  Batch insert error: {e}", file=sys.stderr)
    
    save_state(state)
    print(f"\nDone: {indexed} indexed, {skipped} skipped, {len(new_chunks)} chunks added ({total} total files)")

if __name__ == "__main__":
    scan_dirs = sys.argv[1:] if len(sys.argv) > 1 else [os.path.expanduser("~/.openclaw/workspace")]
    print(f"Pi RAG Index — scanning {len(scan_dirs)} directories...")
    scan_and_index(scan_dirs)
