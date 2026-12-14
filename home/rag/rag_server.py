import os, glob, json, sqlite3, hashlib, urllib.request
import lancedb
from pypdf import PdfReader
from mcp.server.mcpserver import MCPServer

KB_DIR = r"C:\Users\User\OneDrive\Desktop\Project Anubis\knowledge"
DB_DIR = r"C:\Users\User\OneDrive\Desktop\Project Anubis\rag\lancedb"
OPENCODE_DB = os.path.join(os.path.expanduser("~"), r".local\share\opencode\opencode.db")
EMBED_URL = "http://" + "127.0.0.1" + ":" + "1234" + "/v1/embeddings"
EMBED_MODEL = "text-embedding-nomic-embed-text-v1.5"

mcp = MCPServer("anubis-rag")

def get_embedding(text: str):
    payload = json.dumps({"model": EMBED_MODEL, "input": text[:6000]}).encode("utf-8")
    req = urllib.request.Request(EMBED_URL, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["data"][0]["embedding"]

def chunk_text(text: str, size: int = 800, overlap: int = 120):
    text = text.strip()
    if not text:
        return []
    chunks, i = [], 0
    while i < len(text):
        chunks.append(text[i:i + size])
        i += size - overlap
    return chunks

def extract_file_text(path: str) -> str:
    if path.lower().endswith(".pdf"):
        reader = PdfReader(path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

def sync_index():
    db = lancedb.connect(DB_DIR)
    existing_ids = set()
    table = db.open_table("memory") if "memory" in db.table_names() else None
    if table is not None:
        try:
            existing_ids = set(table.to_pandas()["id"].tolist())
        except Exception:
            pass

    new_rows = []
    # Index knowledge folder files
    for ext in ("*.txt", "*.md", "*.pdf", "*.py", "*.json"):
        for path in glob.glob(os.path.join(KB_DIR, "**", ext), recursive=True):
            mtime = os.path.getmtime(path)
            text = extract_file_text(path)
            for idx, chunk in enumerate(chunk_text(text)):
                cid = hashlib.md5(f"file:{path}:{mtime}:{idx}".encode()).hexdigest()
                if cid not in existing_ids:
                    new_rows.append({"id": cid, "source": os.path.basename(path), "text": chunk, "vector": get_embedding(chunk)})

    # Index past OpenCode conversations
    if os.path.exists(OPENCODE_DB):
        try:
            con = sqlite3.connect(f"file:{OPENCODE_DB}?mode=ro", uri=True)
            cur = con.cursor()
            cur.execute("SELECT id, data FROM part WHERE json_extract(data, '$.type') = 'text'")
            for pid, raw in cur.fetchall():
                txt = json.loads(raw).get("text", "").strip()
                if len(txt) < 25:
                    continue
                for idx, chunk in enumerate(chunk_text(txt)):
                    cid = hashlib.md5(f"chat:{pid}:{idx}".encode()).hexdigest()
                    if cid not in existing_ids:
                        new_rows.append({"id": cid, "source": "past_chat", "text": chunk, "vector": get_embedding(chunk)})
            con.close()
        except Exception:
            pass

    if new_rows:
        if table is None:
            db.create_table("memory", data=new_rows)
        else:
            table.add(new_rows)
    return len(new_rows)

@mcp.tool()
def search_memory(query: str, top_k: int = 5) -> str:
    """Search the user's personal knowledge folder and past conversations for relevant facts, notes, or context."""
    try:
        sync_index()
        db = lancedb.connect(DB_DIR)
        if "memory" not in db.table_names():
            return "Memory index is currently empty. Add files to Project Anubis\\knowledge."
        table = db.open_table("memory")
        q_vec = get_embedding(query)
        results = table.search(q_vec).limit(top_k).to_list()
        if not results:
            return "No matching memories found."
        return "\n\n---\n\n".join(f"[Source: {r['source']}]\n{r['text']}" for r in results)
    except Exception as e:
        return f"Memory search error: {e}"

@mcp.tool()
def save_memory(fact: str, category: str = "general") -> str:
    """Save an important fact, preference, or note into the user's organized knowledge folder for permanent recall."""
    try:
        safe_cat = "".join(c for c in category.lower() if c.isalnum() or c in ("-", "_")) or "general"
        folder = os.path.join(KB_DIR, "memories")
        os.makedirs(folder, exist_ok=True)
        file_path = os.path.join(folder, f"{safe_cat}.md")
        with open(file_path, "a", encoding="utf-8") as f:
            f.write(f"- {fact.strip()}\n")
        added = sync_index()
        return f"Saved to knowledge/memories/{safe_cat}.md ({added} new chunk indexed)."
    except Exception as e:
        return f"Save memory error: {e}"

if __name__ == "__main__":
    mcp.run()


