#!/usr/bin/env python3
"""
Pi RAG Query — retrieves relevant context chunks for a query.
Usage: pi-rag-query.py "user question here"
Outputs: retrieved context as markdown (for injection into Pi's system prompt)
"""
import os
import sys

CHROMA_DB_DIR = os.path.expanduser("~/.agent-collab/rag-db")
TOP_K = 5

def query_rag(query_text, top_k=TOP_K):
    try:
        import chromadb
        from chromadb.utils import embedding_functions
        client = chromadb.PersistentClient(path=CHROMA_DB_DIR)
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name='all-MiniLM-L6-v2')
        collection = client.get_collection("pi-rag", embedding_function=ef)
        results = collection.query(
            query_texts=[query_text],
            n_results=top_k
        )
        return results
    except Exception as e:
        print(f"<!-- RAG error: {e} -->", file=sys.stderr)
        return None

def format_context(results):
    if not results or not results.get("documents") or not results["documents"][0]:
        return ""
    
    lines = []
    lines.append("<context>")
    for i, (doc, meta, dist) in enumerate(zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0] if results.get("distances") else [0] * len(results["documents"][0])
    )):
        source = meta.get("source", "unknown")
        score = 1.0 - dist  # cosine similarity
        lines.append(f"\n<!-- chunk {i+1}: {source} (relevance: {score:.2f}) -->")
        lines.append(doc[:800])  # truncate per chunk
    lines.append("\n</context>")
    return "\n".join(lines)

if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read().strip()
    if not query:
        print("No query provided", file=sys.stderr)
        sys.exit(1)
    
    results = query_rag(query)
    context = format_context(results)
    if context.strip():
        print(context)
