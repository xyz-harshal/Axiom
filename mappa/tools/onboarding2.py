#!/usr/bin/env python3
"""
100% Passive Linux Command Knowledge Base Builder.
Scans the filesystem for executables and reads raw man-page files directly from disk.
NO shell commands are executed during the build process.
"""

import os
import re
import json
import glob
import gzip
import hashlib
import argparse
import warnings
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from collections import defaultdict

warnings.filterwarnings('ignore')

try:
    import chromadb
except ImportError:
    print("ERROR: chromadb required. Run: pip install chromadb")
    exit(1)

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    print("ERROR: sentence-transformers required. Run: pip install sentence-transformers")
    exit(1)

# --- DEFAULTS ---
DEFAULT_DB_PATH = "./linux_cmd_db"
DEFAULT_KG_PATH = "./linux_cmd_kg.json"
DEFAULT_MODEL = "all-MiniLM-L6-v2"

@dataclass
class CommandInfo:
    name: str
    path: str
    source: str
    documentation: str
    description: str
    category: str = "general"

# ==============================================================================
# PHASE 1: DISCOVER EXECUTABLES (File I/O only, no execution)
# ==============================================================================

class CommandDiscovery:
    def __init__(self):
        self.paths = self._get_paths()

    def _get_paths(self) -> List[str]:
        path_env = os.environ.get('PATH', '')
        paths = [p for p in path_env.split(':') if os.path.isdir(p)]
        extra = ['/sbin', '/usr/sbin', '/usr/local/sbin', '/snap/bin', '/opt/*/bin',
                 '/usr/games', f'{os.path.expanduser("~")}/.local/bin',
                 f'{os.path.expanduser("~")}/.cargo/bin', f'{os.path.expanduser("~")}/.nvm/versions/node/*/bin']
        for p in extra:
            paths.extend(glob.glob(p))
        return list(set(p for p in paths if os.path.isdir(p)))

    def discover(self) -> Dict[str, str]:
        print(f"[1/4] Scanning {len(self.paths)} directories for executables...")
        commands = {}
        for d in self.paths:
            try:
                for entry in os.scandir(d):
                    # Only check if it's a file and executable bit is set. DO NOT RUN IT.
                    if entry.is_file(follow_symlinks=True) and os.access(entry.path, os.X_OK):
                        if not any(x in entry.path for x in ['.so', '.so.', '.pyc', '.a', '.o']):
                            if entry.name not in commands:
                                commands[entry.name] = entry.path
            except (PermissionError, OSError):
                continue
        print(f"      Found {len(commands)} executable files.")
        return commands

# ==============================================================================
# PHASE 2: PASSIVE MAN-PAGE PARSER (Reads .gz files directly)
# ==============================================================================

class OfflineManPageParser:
    """Parses raw groff/nroff man page files directly from /usr/share/man without executing anything."""
    
    def __init__(self):
        # Map to store command_name -> actual man file path
        self.man_file_map = {}
        self._build_man_file_index()

    def _build_man_file_index(self):
        """Scan standard man directories to map command names to their .gz files."""
        print("[2/4] Indexing local man-page repositories...")
        man_dirs = ['/usr/share/man', '/usr/local/share/man', '/snap/man']
        
        for man_base in man_dirs:
            if not os.path.exists(man_base): continue
            # man1 = user commands, man8 = system admin, etc.
            for section_dir in glob.glob(os.path.join(man_base, 'man*')):
                if not os.path.isdir(section_dir): continue
                for man_file in glob.glob(os.path.join(section_dir, '*.gz')):
                    # Filename is usually 'command.1.gz' or 'command.8.gz'
                    base_name = os.path.basename(man_file).split('.')[0]
                    if base_name not in self.man_file_map:
                        self.man_file_map[base_name] = man_file
                        
        print(f"      Indexed {len(self.man_file_map)} man pages.")

    def _clean_groff(self, text: str) -> str:
        """Strip nroff/groff formatting macros, leaving plain text."""
        # Remove common macro lines (.SH, .TP, .PP, .BR, .B, etc.)
        text = re.sub(r'^\.[A-Z][a-z]?\s.*$', '', text, flags=re.MULTILINE)
        text = re.sub(r'^\.(IP|TP|PP|BR|B|I|RS|RE|HP|PD|sp|nf|fi|SS|TH|dt|PD|in|ft).*$', '', text, flags=re.MULTILINE)

        # Remove inline formatting: \fB, \fI, \fP, \fR
        text = re.sub(r'\\f[BIPR]', '', text)
        # Remove special character escapes
        text = re.sub(r'\\[*]', '', text)
        text = re.sub(r'\\\((oq|cq|lq|rq)', '"', text)
        text = re.sub(r'\\-&', '-', text)
        text = re.sub(r'\\-', '-', text)
        text = re.sub(r'\\', '', text)

        # Collapse whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        return text

    def _extract_description(self, raw_text: str) -> str:
        """Extract the one-line description from the NAME section of raw man page text."""
        # Pattern 1: .SH NAME or .Sh NAME or .SH "NAME" followed by "cmd - description"
        name_match = re.search(r'\.[Ss][Hh]\s+"?NAME"?\s*\n(.+?)(?:\n\.[Ss][Hh]|\n\.[Ss][Ss]|\Z)', raw_text, re.DOTALL)
        if name_match:
            name_content = name_match.group(1).strip()
            # Strip comment lines starting with ."
            name_content = re.sub(r'^\..*$', '', name_content, flags=re.MULTILINE).strip()
            # Remove groff formatting from the name line
            name_content = re.sub(r'\\f[BIPR]', '', name_content)
            name_content = re.sub(r'\\[*]', '', name_content)
            name_content = re.sub(r'\{f[BIPR]\}', '', name_content)
            # "cmd - description" or "cmd, cmd2 - description"
            dash_match = re.search(r'[-–—]\s*(.+)', name_content)
            if dash_match:
                return dash_match.group(1).strip()[:150]
            # Fallback: return the whole name section cleaned
            cleaned = re.sub(r'\s+', ' ', name_content).strip()
            if cleaned and len(cleaned) > 2:
                return cleaned[:150]

        # Pattern 2: BSD mandoc format - .Nm command / .Nd description
        nd_match = re.search(r'\.Nd\s+(.+?)(?:\n|$)', raw_text)
        if nd_match:
            desc = nd_match.group(1).strip()
            # Clean any inline formatting
            desc = re.sub(r'\\f[BIPR]', '', desc)
            desc = re.sub(r'\\[*]', '', desc)
            desc = re.sub(r'\s+', ' ', desc).strip()
            if desc:
                return desc[:150]

        # Pattern 3: Search in cleaned text
        clean = self._clean_groff(raw_text)
        desc_match = re.search(r'NAME\s+(.*?)\s+(?:DESCRIPTION|SYNOPSIS|OPTIONS|FLAGS)', clean, re.DOTALL)
        if desc_match:
            desc = desc_match.group(1).strip()
            dash_match = re.search(r'[-–—]\s*(.+)', desc)
            if dash_match:
                return dash_match.group(1).strip()[:150]
            if desc and len(desc) > 2:
                return desc[:150]

        return "No description available"

    def parse_command(self, name: str, exec_path: str) -> CommandInfo:
        """Read and parse the man page for a command entirely from disk."""
        man_file = self.man_file_map.get(name)
        
        if not man_file or not os.path.exists(man_file):
            return CommandInfo(name, exec_path, "none", "", "No documentation available", self._guess_category(exec_path))

        try:
            with gzip.open(man_file, 'rt', encoding='utf-8', errors='ignore') as f:
                raw_text = f.read()
        except Exception:
            return CommandInfo(name, exec_path, "none", "", "No documentation available", self._guess_category(exec_path))

        clean_text = self._clean_groff(raw_text)
        if not clean_text:
            return CommandInfo(name, exec_path, "none", "", "No documentation available", self._guess_category(exec_path))

        # Extract description from raw text before cleaning
        desc = self._extract_description(raw_text)

        category = self._guess_category(exec_path)
        
        return CommandInfo(
            name=name,
            path=exec_path,
            source="man_file",
            documentation=clean_text,
            description=desc,
            category=category
        )

    def _guess_category(self, path: str) -> str:
        p = path.lower()
        if '/sbin' in p: return "system"
        if any(x in p for x in ['network', 'ip', 'tcp', 'ssh', 'curl', 'wget', 'netstat']): return "network"
        if any(x in p for x in ['grep', 'sed', 'awk', 'vim', 'nano', 'less']): return "text"
        if any(x in p for x in ['apt', 'yum', 'pip', 'npm', 'snap', 'dpkg']): return "package"
        if any(x in p for x in ['tar', 'gzip', 'zip', 'bzip2']): return "compression"
        if any(x in p for x in ['gcc', 'git', 'python', 'node', 'make', 'cargo']): return "dev"
        return "general"

# ==============================================================================
# PHASE 3: VECTOR DATABASE CREATION
# ==============================================================================

class TextChunker:
    def __init__(self, size=500):
        self.size = size

    def chunk(self, cmd: CommandInfo) -> List[Dict]:
        chunks = [{'text': f"Cmd: {cmd.name}\nDesc: {cmd.description}\nCat: {cmd.category}",
                   'meta': {'command': cmd.name, 'category': cmd.category, 'chunk_type': 'summary'}}]
        if not cmd.documentation: return chunks
        
        header = f"Cmd: {cmd.name}\n"
        # Simple chunking by estimated token length
        for i in range(0, len(cmd.documentation), self.size):
            chunk_text = header + cmd.documentation[i:i+self.size]
            chunks.append({'text': chunk_text, 
                           'meta': {'command': cmd.name, 'category': cmd.category, 'chunk_type': 'section'}})
        return chunks

class VectorDB:
    def __init__(self, path: str, model_name: str):
        print(f"[3/4] Loading embedding model: {model_name}...")
        self.model = SentenceTransformer(model_name)
        os.makedirs(path, exist_ok=True)
        self.client = chromadb.PersistentClient(path=path)
        self.col = self.client.get_or_create_collection("linux_commands", metadata={"model": model_name})

    def build(self, commands: List[CommandInfo], batch=100):
        print(f"      Chunking and embedding {len(commands)} commands...")
        chunker = TextChunker()
        all_chunks = [c for cmd in commands for c in chunker.chunk(cmd)]
        
        for i in range(0, len(all_chunks), batch):
            b = all_chunks[i:i+batch]
            ids = [hashlib.sha256(t['text'].encode()).hexdigest()[:32] for t in b]
            embs = self.model.encode([t['text'] for t in b]).tolist()
            self.col.upsert(ids=ids, embeddings=embs, documents=[t['text'] for t in b], metadatas=[t['meta'] for t in b])
            if (i+batch) % 1000 < batch: print(f"      Embedded {min(i+batch, len(all_chunks))}/{len(all_chunks)} chunks...")
        
        print(f"      Vector DB created with {self.col.count()} chunks.")

    def search(self, query: str, n=5) -> List[Dict]:
        emb = self.model.encode([query]).tolist()
        res = self.col.query(query_embeddings=emb, n_results=n, include=['documents', 'metadatas', 'distances'])
        return [{'cmd': m['command'], 'cat': m.get('category',''), 'score': 1-d, 'text': t}
                for t, m, d in zip(res['documents'][0], res['metadatas'][0], res['distances'][0])]

# ==============================================================================
# PHASE 4: COMPRESSION TO KNOWLEDGE GRAPH
# ==============================================================================

class KnowledgeGraphCompressor:
    FLAG_RE = re.compile(r'(\s)(-{1,2}[\w][\w=-]*)\s+([A-Z][^.\n]{5,80})')

    def compress(self, db_path: str, out_path: str):
        print(f"[4/4] Compressing to Knowledge Graph...")
        client = chromadb.PersistentClient(path=db_path)
        col = client.get_collection("linux_commands")
        
        # Paginate to avoid SQLite variable limit (~32k variables per query)
        total = col.count()
        batch_size = 10000
        all_docs = []
        all_metas = []
        
        for offset in range(0, total, batch_size):
            batch = col.get(include=['metadatas', 'documents'], limit=batch_size, offset=offset)
            all_docs.extend(batch['documents'])
            all_metas.extend(batch['metadatas'])
            print(f"      Loaded {len(all_docs)}/{total} chunks...")
        
        data = {'documents': all_docs, 'metadatas': all_metas}
        
        cmds = defaultdict(lambda: {'docs': [], 'meta': {}})
        for m, d in zip(data['metadatas'], data['documents']):
            cmds[m['command']]['docs'].append(d)
            if not cmds[m['command']]['meta']: cmds[m['command']]['meta'] = m
            
        all_cmds = set(cmds.keys())
        graph = {}
        
        for name, cdata in cmds.items():
            text = "\n".join(cdata['docs'])
            meta = cdata['meta']
            
            flags = {m.group(2): m.group(3).strip() for m in self.FLAG_RE.finditer(text) if len(m.group(3).strip()) > 3}
            related = list(set(m.group(1) for m in re.finditer(r'\b([a-z_][\w-]{1,15})\b', text[int(len(text)*0.8):]) 
                               if m.group(1) in all_cmds and m.group(1) != name))[:4]
            
            node = {"c": meta.get('category', 'general'), "d": meta.get('description', '')[:80]}
            if flags: node["f"] = flags
            if related: node["r"] = related
            graph[name] = node

        with open(out_path, 'w') as f:
            json.dump(graph, f, separators=(',', ':'))
            
        size_kb = os.path.getsize(out_path) / 1024
        print(f"      Saved KG to {out_path} ({size_kb:.1f} KB, {len(graph)} nodes).")

# ==============================================================================
# PHASE 5: VIEWER & QUERY INTERFACE
# ==============================================================================

class Viewer:
    def __init__(self, db_path: str, kg_path: str, model_name: str):
        self.db_path, self.kg_path = db_path, kg_path
        self.model = SentenceTransformer(model_name)
        self.kg = None
        if os.path.exists(kg_path):
            with open(kg_path, 'r') as f: self.kg = json.load(f)

    def search_vector(self, query: str, n=5, as_json=False):
        client = chromadb.PersistentClient(path=self.db_path)
        col = client.get_collection("linux_commands")
        emb = self.model.encode([query]).tolist()
        res = col.query(query_embeddings=emb, n_results=n, include=['documents', 'metadatas', 'distances'])
        results = [{'cmd': m['command'], 'cat': m.get('category',''), 'score': round(1-d, 3), 'text': t}
                   for t, m, d in zip(res['documents'][0], res['metadatas'][0], res['distances'][0])]
        self._print(results, as_json)

    def lookup_kg(self, cmd: str, as_json=False):
        if not self.kg: print("KG not found. Run build/compress first."); return
        node = self.kg.get(cmd)
        if not node: print(f"Command '{cmd}' not found."); return
        formatted = {"command": cmd}
        formatted.update(node)
        self._print([formatted], as_json)

    def dump_category(self, category: str, as_json=False):
        if not self.kg: print("KG not found."); return
        out = [{"cmd": k, "desc": v.get("d"), "flags": list(v.get("f", {}).keys())} 
               for k, v in self.kg.items() if v.get("c") == category]
        self._print(out, as_json)

    def stats(self):
        client = chromadb.PersistentClient(path=self.db_path)
        col = client.get_collection("linux_commands")
        db_count = col.count()
        kg_count = len(self.kg) if self.kg else 0
        kg_size = os.path.getsize(self.kg_path)/1024 if self.kg and os.path.exists(self.kg_path) else 0
        print("\n=== KNOWLEDGE BASE STATS ===")
        print(f"Vector DB Chunks:  {db_count:,}")
        print(f"KG Command Nodes:  {kg_count:,}")
        print(f"KG File Size:      {kg_size:.1f} KB")
        print(f"Est. KG Tokens:    ~{int(kg_size * 0.3):,} (to load entire graph into LLM context)\n")

    def _print(self, data, as_json):
        if as_json: print(json.dumps(data, indent=2))
        else:
            for item in data:
                if 'score' in item: 
                    print(f"\n[{item['cmd']}] (Score: {item['score']})\n  {item['text'][:300]}...")
                elif 'f' in item and 'c' in item: 
                    print(f"\n[{item.get('command')}]\n  Cat: {item['c']}\n  Desc: {item['d']}")
                    if item.get('f'): print(f"  Flags: {json.dumps(item['f'], indent=4)}")
                    if item.get('r'): print(f"  Related: {item['r']}")
                else: 
                    print(f"- {item['cmd']}: {item['desc']} [{', '.join(item['flags'][:5])}...]")

# ==============================================================================
# MAIN CLI
# ==============================================================================

def main():
    parser = argparse.ArgumentParser(description="100% Passive Linux Command KB Tool",
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="""Examples:
  python linux_kb_passive.py all                     # Full build + compress (NO execution)
  python linux_kb_passive.py build                   # Only build vector DB
  python linux_kb_passive.py compress                # Only generate KG from DB
  python linux_kb_passive.py search "find large files"
  python linux_kb_passive.py lookup tar --json
  python linux_kb_passive.py cat-network
  python linux_kb_passive.py stats
""")
    parser.add_argument('--db', default=DEFAULT_DB_PATH, help='Vector DB path')
    parser.add_argument('--kg', default=DEFAULT_KG_PATH, help='Knowledge Graph JSON path')
    parser.add_argument('--model', default=DEFAULT_MODEL, help='Embedding model')
    parser.add_argument('--max', type=int, help='Max commands (for fast testing)')
    parser.add_argument('--json', action='store_true', help='Output raw JSON')
    
    sub = parser.add_subparsers(dest='action')
    sub.add_parser('all', help='Build Vector DB, then compress to KG')
    sub.add_parser('build', help='Build Vector DB only')
    sub.add_parser('compress', help='Compress Vector DB to KG only')
    
    s_search = sub.add_parser('search', help='Semantic search (Vector DB)')
    s_search.add_argument('query', help='Search query')
    s_search.add_argument('-n', type=int, default=5, help='Results count')
    
    s_lookup = sub.add_parser('lookup', help='Exact lookup (Knowledge Graph)')
    s_lookup.add_argument('cmd', help='Command name')
    
    s_cat = sub.add_parser('cat', help='Dump category from KG')
    s_cat.add_argument('category', help='Category name')
    sub.add_parser('stats', help='Show statistics')

    args = parser.parse_args()
    if not args.action: parser.print_help(); exit(1)

    if args.action in ['all', 'build', 'compress']:
        if args.action in ['all', 'build']:
            cmds_dict = CommandDiscovery().discover()
            if args.max: cmds_dict = dict(list(cmds_dict.items())[:args.max])
            
            parser = OfflineManPageParser()
            cmds_info = [parser.parse_command(n, p) for n, p in cmds_dict.items()]
            docs_found = sum(1 for c in cmds_info if c.source != "none")
            print(f"      Parsed docs for {docs_found}/{len(cmds_info)} commands from disk.")
            
            vdb = VectorDB(args.db, args.model)
            vdb.build(cmds_info)
            
        if args.action in ['all', 'compress']:
            KnowledgeGraphCompressor().compress(args.db, args.kg)
        print("\n✅ Done.")

    elif args.action in ['search', 'lookup', 'cat', 'stats']:
        viewer = Viewer(args.db, args.kg, args.model)
        if args.action == 'search':
            viewer.search_vector(getattr(args, 'query', ''), n=getattr(args, 'n', 5), as_json=args.json)
        elif args.action == 'lookup':
            viewer.lookup_kg(getattr(args, 'cmd', ''), as_json=args.json)
        elif args.action == 'cat':
            viewer.dump_category(getattr(args, 'category', ''), as_json=args.json)
        elif args.action == 'stats':
            viewer.stats()

if __name__ == "__main__":
    main()