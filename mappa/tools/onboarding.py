#!/usr/bin/env python3
"""
Linux Terminal Commands Vector Knowledge Base Builder

Scans the system for all terminal commands, extracts their documentation
(man pages, help text), and creates a vector database for AI agent reference.
"""

import os
import sys
import subprocess
import hashlib
import re
import glob
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings
warnings.filterwarnings('ignore')

try:
    import chromadb
    from chromadb.config import Settings
except ImportError:
    print("ERROR: Please install chromadb: pip install chromadb")
    sys.exit(1)

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    print("ERROR: Please install sentence-transformers: pip install sentence-transformers")
    sys.exit(1)


@dataclass
class CommandInfo:
    """Information about a terminal command"""
    name: str
    path: str
    source: str  # 'man', 'help', 'none'
    documentation: str
    description: str
    category: str = "general"
    aliases: List[str] = field(default_factory=list)


class CommandDiscovery:
    """Discover all executable commands on the system"""

    def __init__(self):
        self.paths = self._get_paths()
        self.commands = {}

    def _get_paths(self) -> List[str]:
        """Get all directories in PATH plus common system locations"""
        path_env = os.environ.get('PATH', '')
        paths = [p for p in path_env.split(':') if os.path.isdir(p)]

        # Add common system directories that might not be in PATH
        extra_paths = [
            '/sbin', '/usr/sbin', '/usr/local/sbin',
            '/bin', '/usr/bin', '/usr/local/bin',
            '/snap/bin', '/snap/current/bin',
            '/flatpak/bin', '/var/lib/flatpak/exports/bin',
            '/opt/bin', '/opt/*/bin',
            '/usr/games', '/usr/local/games',
        ]

        # Add user-specific paths
        home = os.path.expanduser('~')
        user_paths = [
            f'{home}/.local/bin',
            f'{home}/.cargo/bin',
            f'{home}/.npm-global/bin',
            f'{home}/.nvm/versions/node/*/bin',
            f'{home}/.go/bin',
            f'{home}/.pyenv/shims',
            f'{home}/.bun/bin',
            f'{home}/.deno/bin',
            f'{home}/.volta/bin',
            f'{home}/.jenv/shims',
            f'{home}/.sdkman/candidates/*/current/bin',
        ]
        extra_paths.extend(user_paths)

        for p in extra_paths:
            if '*' in p:
                paths.extend(glob.glob(p))
            elif os.path.isdir(p) and p not in paths:
                paths.append(p)

        return list(set(paths))

    def _is_executable(self, path: str) -> bool:
        """Check if a file is executable"""
        try:
            return os.path.isfile(path) and os.access(path, os.X_OK)
        except (OSError, PermissionError):
            return False

    def _is_likely_command(self, path: str) -> bool:
        """Filter out non-command executables"""
        if path.endswith('.so') or '.so.' in path:
            return False
        if path.endswith(('.o', '.a', '.pyc', '.pyo', '.class', '.jar', '.dll', '.exe')):
            return False
        skip_dirs = {'lib', 'lib64', 'share', 'include', 'doc', 'man', 'info', 'locale', 'fonts'}
        parts = Path(path).parts
        if len(parts) > 3 and parts[-2] in skip_dirs:
            return False
        return True

    def discover_commands(self) -> Dict[str, str]:
        """Discover all commands on the system"""
        print(f"Scanning {len(self.paths)} directories for commands...")

        for directory in self.paths:
            try:
                for entry in os.scandir(directory):
                    if entry.is_file(follow_symlinks=True) and self._is_executable(entry.path):
                        if self._is_likely_command(entry.path):
                            name = entry.name
                            if name not in self.commands:
                                self.commands[name] = entry.path
            except (PermissionError, OSError):
                continue

        print(f"Found {len(self.commands)} commands")
        return self.commands


class DocumentationExtractor:
    """Extract documentation from commands"""

    def __init__(self, timeout: int = 10):
        self.timeout = timeout
        self._cache = {}

    def get_man_page(self, command: str) -> Optional[str]:
        """Get man page for a command"""
        cache_key = f"man:{command}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        # Try different man sections
        sections = ['1', '1p', '8', '5', '2', '3', '3p', '4', '6', '7', '9']
        for section in sections:
            try:
                result = subprocess.run(
                    ['man', '-P', 'cat', f'{section} {command}'.strip()],
                    capture_output=True, text=True, timeout=self.timeout,
                    env={**os.environ, 'MANWIDTH': '10000', 'TERM': 'dumb'}
                )
                if result.returncode == 0 and len(result.stdout.strip()) > 50:
                    self._cache[cache_key] = result.stdout
                    return result.stdout
            except (subprocess.TimeoutExpired, Exception):
                continue

        # Try without section
        try:
            result = subprocess.run(
                ['man', '-P', 'cat', command],
                capture_output=True, text=True, timeout=self.timeout,
                env={**os.environ, 'MANWIDTH': '10000', 'TERM': 'dumb'}
            )
            if result.returncode == 0 and len(result.stdout.strip()) > 50:
                self._cache[cache_key] = result.stdout
                return result.stdout
        except (subprocess.TimeoutExpired, Exception):
            pass

        self._cache[cache_key] = None
        return None

    def get_help_output(self, command_path: str) -> Optional[str]:
        """Get --help output from a command"""
        cache_key = f"help:{command_path}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        help_flags = ['--help', '-h', '-help', '-?']

        for flag in help_flags:
            try:
                result = subprocess.run(
                    [command_path, flag],
                    capture_output=True, text=True, timeout=self.timeout,
                    env={**os.environ, 'TERM': 'dumb', 'COLUMNS': '200'}
                )
                output = result.stdout or result.stderr
                if output and len(output.strip()) > 20:
                    self._cache[cache_key] = output
                    return output
            except (subprocess.TimeoutExpired, PermissionError, Exception):
                continue

        self._cache[cache_key] = None
        return None

    def get_info_page(self, command: str) -> Optional[str]:
        """Get info page for a command"""
        cache_key = f"info:{command}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        try:
            result = subprocess.run(
                ['info', '--subnodes', command],
                capture_output=True, text=True, timeout=self.timeout
            )
            if result.returncode == 0 and len(result.stdout.strip()) > 50:
                self._cache[cache_key] = result.stdout
                return result.stdout
        except (subprocess.TimeoutExpired, FileNotFoundError, Exception):
            pass

        self._cache[cache_key] = None
        return None

    def extract_description(self, doc: str, max_len: int = 200) -> str:
        """Extract a short description from documentation"""
        if not doc:
            return "No description available"

        lines = doc.strip().split('\n')

        # Look for NAME section first (standard man page format)
        in_name = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.upper() == 'NAME':
                in_name = True
                continue
            if in_name:
                # NAME section typically has: command - description
                if stripped and not stripped.upper().startswith(('SYNOPSIS', 'DESCRIPTION')):
                    match = re.search(r'[-–—]\s*(.+)', stripped)
                    if match:
                        desc = match.group(1).strip()
                        return desc[:max_len] + ('...' if len(desc) > max_len else '')
                    cleaned = re.sub(r'\s+', ' ', stripped).strip()
                    if len(cleaned) > 10:
                        return cleaned[:max_len] + ('...' if len(cleaned) > max_len else '')
                break

        # Look for DESCRIPTION section
        in_description = False
        for line in lines:
            stripped = line.strip()
            if stripped.upper().startswith('DESCRIPTION'):
                in_description = True
                continue
            if in_description and stripped:
                cleaned = re.sub(r'\s+', ' ', stripped).strip()
                if len(cleaned) > 10:
                    return cleaned[:max_len] + ('...' if len(cleaned) > max_len else '')

        # Fallback: first meaningful line
        for line in lines:
            stripped = line.strip()
            if stripped and len(stripped) > 10 and not stripped.startswith('-'):
                cleaned = re.sub(r'\s+', ' ', stripped).strip()
                if not cleaned.upper().startswith(('SYNOPSIS', 'USAGE', 'OPTIONS', 'EXAMPLES')):
                    return cleaned[:max_len] + ('...' if len(cleaned) > max_len else '')

        return "No description available"

    def categorize_command(self, command: str, path: str, doc: str) -> str:
        """Categorize a command based on its path and documentation"""
        path_lower = path.lower()
        doc_lower = (doc or '').lower()[:500]

        categories = {
            'network': ['network', 'ip ', 'tcp', 'udp', 'dns', 'dhcp', 'ping', 'traceroute',
                       'curl', 'wget', 'ssh', 'scp', 'sftp', 'ftp', 'netstat', 'ss ', 'nmap',
                       'nc ', 'socat', 'wireshark', 'tcpdump', 'nslookup', 'dig', 'host',
                       'ifconfig', 'iwconfig', 'nmcli', 'nmtui', 'arp', 'route', 'iproute'],
            'filesystem': ['mount', 'umount', 'fsck', 'mkfs', 'fdisk', 'parted', 'lsblk',
                          'blkid', 'find', 'locate', 'ln ', 'mv ', 'cp ', 'rm ', 'mkdir',
                          'rmdir', 'touch', 'stat', 'file', 'tree', 'rsync', 'sync',
                          'e2fsck', 'xfs_repair', 'btrfs', 'zfs'],
            'process': ['ps ', 'top', 'htop', 'kill', 'pkill', 'pgrep', 'nice', 'renice',
                       'nohup', 'bg', 'fg', 'jobs', 'wait', 'sleep', 'timeout', 'lsof',
                       'strace', 'ltrace', 'iotop', 'pidof', 'fuser'],
            'user': ['useradd', 'userdel', 'usermod', 'groupadd', 'groupdel', 'passwd',
                    'su ', 'sudo', 'who', 'whoami', 'id', 'w ', 'last', 'login', 'chage',
                    'chpasswd', 'newusers', 'pwck', 'grpck'],
            'package': ['apt', 'yum', 'dnf', 'pacman', 'snap', 'flatpak', 'pip', 'npm',
                       'gem', 'cargo', 'dpkg', 'rpm', 'apt-get', 'apt-cache', 'zypper',
                       'emerge', 'xbps', 'pkg', 'brew'],
            'text': ['grep', 'sed', 'awk', 'cut', 'sort', 'uniq', 'wc ', 'head', 'tail',
                    'tee', 'tr ', 'paste', 'join', 'split', 'fmt', 'fold', 'pr ', 'expand',
                    'column', 'rev', 'tac', 'cat ', 'less', 'more', 'diff', 'patch',
                    'vim', 'vi ', 'nano', 'ed ', 'emacs', 'micro'],
            'system': ['systemctl', 'journalctl', 'uname', 'hostname', 'date', 'uptime',
                      'dmesg', 'lsmod', 'modprobe', 'insmod', 'rmmod', 'sysctl', 'service',
                      'init', 'shutdown', 'reboot', 'halt', 'poweroff', 'runlevel',
                      'systemd', 'loginctl', 'machinectl', 'busctl'],
            'compression': ['tar', 'gzip', 'gunzip', 'bzip2', 'bunzip2', 'xz', 'unxz',
                           'zip', 'unzip', '7z', '7za', 'zstd', 'lz4', 'lzop', 'ar', 'cpio'],
            'disk': ['dd ', 'fdisk', 'parted', 'gdisk', 'cfdisk', 'mkfs', 'fsck', 'df ',
                    'du ', 'ncdu', 'baobab', 'lsblk', 'blkid', 'partprobe', 'sync',
                    'fstrim', 'mount', 'umount', 'losetup', 'mdadm', 'lvs', 'vgs', 'pvs'],
            'security': ['chmod', 'chown', 'chgrp', 'setfacl', 'getfacl', 'selinux',
                        'semanage', 'sestatus', 'iptables', 'nft', 'firewalld', 'ufw',
                        'gpg', 'gpg2', 'ssh-keygen', 'openssl', 'certbot', 'ssl'],
            'shell': ['echo', 'printf', 'read', 'set', 'unset', 'export', 'alias',
                     'unalias', 'source', 'history', 'type', 'which', 'whereis', 'command',
                     'builtin', 'eval', 'exec', 'shift', 'getopts', 'trap', 'return',
                     'break', 'continue', 'test', 'true', 'false', 'let', 'local',
                     'declare', 'typeset', 'readonly', 'pushd', 'popd', 'dirs'],
            'development': ['gcc', 'g++', 'cc', 'make', 'cmake', 'git', 'gdb', 'valgrind',
                          'python', 'python3', 'perl', 'ruby', 'node', 'java', 'javac',
                          'go', 'rustc', 'cargo', 'pip', 'pip3', 'virtualenv', 'poetry',
                          'npm', 'yarn', 'pnpm', 'docker', 'podman', 'kubectl'],
        }

        for category, keywords in categories.items():
            for keyword in keywords:
                if keyword in path_lower or keyword in doc_lower:
                    return category

        # Path-based fallback categorization
        if '/sbin' in path:
            return 'system'
        elif '/snap' in path:
            return 'snap'
        elif '/flatpak' in path:
            return 'flatpak'
        elif '.pyenv' in path or '/pip' in path:
            return 'development'
        elif '.cargo' in path:
            return 'development'
        elif '.npm' in path or '.nvm' in path or '.volta' in path or '.bun' in path:
            return 'development'
        elif '.go' in path:
            return 'development'

        return 'general'

    def extract_command(self, name: str, path: str) -> CommandInfo:
        """Extract documentation for a command"""
        doc = ""
        source = "none"

        # Try man page first (best documentation)
        man_doc = self.get_man_page(name)
        if man_doc:
            doc = man_doc
            source = "man"
        else:
            # Try info page
            info_doc = self.get_info_page(name)
            if info_doc:
                doc = info_doc
                source = "info"
            else:
                # Fall back to --help
                help_doc = self.get_help_output(path)
                if help_doc:
                    doc = help_doc
                    source = "help"

        description = self.extract_description(doc) if doc else "No documentation available"
        category = self.categorize_command(name, path, doc)

        return CommandInfo(
            name=name,
            path=path,
            source=source,
            documentation=doc,
            description=description,
            category=category
        )


class TextChunker:
    """Split documentation into chunks for vectorization"""

    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_documentation(self, cmd_info: CommandInfo) -> List[Dict]:
        """Chunk command documentation with metadata"""
        chunks = []

        # Always create a summary chunk
        summary_chunk = {
            'text': f"Command: {cmd_info.name}\nDescription: {cmd_info.description}\nCategory: {cmd_info.category}\nPath: {cmd_info.path}",
            'metadata': {
                'command': cmd_info.name,
                'path': cmd_info.path,
                'source': cmd_info.source,
                'category': cmd_info.category,
                'chunk_type': 'summary'
            }
        }
        chunks.append(summary_chunk)

        if not cmd_info.documentation:
            return chunks

        # Header for all content chunks
        header = f"Command: {cmd_info.name}\n"

        # Try to split by sections (man page format)
        sections = self._split_by_sections(cmd_info.documentation)

        if len(sections) > 1:
            for section_name, section_content in sections:
                chunk_text = header + f"Section: {section_name}\n{section_content}"
                if len(chunk_text) <= self.chunk_size:
                    chunks.append({
                        'text': chunk_text,
                        'metadata': {
                            'command': cmd_info.name,
                            'path': cmd_info.path,
                            'source': cmd_info.source,
                            'category': cmd_info.category,
                            'section': section_name,
                            'chunk_type': 'section'
                        }
                    })
                else:
                    # Split large sections
                    sub_chunks = self._split_text(section_content)
                    for i, sub_chunk in enumerate(sub_chunks):
                        chunk_text = header + f"Section: {section_name}\n{sub_chunk}"
                        chunks.append({
                            'text': chunk_text,
                            'metadata': {
                                'command': cmd_info.name,
                                'path': cmd_info.path,
                                'source': cmd_info.source,
                                'category': cmd_info.category,
                                'section': section_name,
                                'chunk_index': i,
                                'chunk_type': 'section_part'
                            }
                        })
        else:
            # No clear sections, chunk the whole document
            full_chunks = self._split_text(cmd_info.documentation)
            for i, chunk in enumerate(full_chunks):
                chunk_text = header + chunk
                chunks.append({
                    'text': chunk_text,
                    'metadata': {
                        'command': cmd_info.name,
                        'path': cmd_info.path,
                        'source': cmd_info.source,
                        'category': cmd_info.category,
                        'chunk_index': i,
                        'chunk_type': 'content'
                    }
                })

        return chunks

    def _split_by_sections(self, doc: str) -> List[Tuple[str, str]]:
        """Split documentation by man page sections"""
        sections = []
        current_section = "INTRODUCTION"
        current_content = []

        section_pattern = re.compile(r'^[A-Z][A-Z\s\-]+$', re.MULTILINE)

        lines = doc.split('\n')

        for line in lines:
            stripped = line.strip()
            if section_pattern.match(stripped) and len(stripped) < 50 and not stripped.endswith('.'):
                if current_content:
                    content = '\n'.join(current_content).strip()
                    if content:
                        sections.append((current_section, content))
                current_section = stripped
                current_content = []
            else:
                current_content.append(line)

        if current_content:
            content = '\n'.join(current_content).strip()
            if content:
                sections.append((current_section, content))

        if len(sections) <= 1:
            return [("FULL", doc)]

        return sections

    def _split_text(self, text: str) -> List[str]:
        """Split text into chunks of approximately chunk_size"""
        chunks = []
        text = text.strip()

        if len(text) <= self.chunk_size:
            return [text]

        paragraphs = re.split(r'\n\s*\n', text)
        current_chunk = []
        current_length = 0

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue

            para_len = len(para)

            if current_length + para_len > self.chunk_size and current_chunk:
                chunks.append('\n\n'.join(current_chunk))
                overlap_text = current_chunk[-1] if current_chunk else ""
                current_chunk = []
                current_length = 0

                if overlap_text and self.chunk_overlap > 0:
                    overlap_lines = overlap_text.split('\n')
                    for line in reversed(overlap_lines):
                        if len(line) + current_length <= self.chunk_overlap:
                            current_chunk.insert(0, line)
                            current_length += len(line) + 1
                        else:
                            break

            current_chunk.append(para)
            current_length += para_len + 2

        if current_chunk:
            chunks.append('\n\n'.join(current_chunk))

        return chunks if chunks else [text[:self.chunk_size]]


class VectorKnowledgeBase:
    """Create and manage the vector knowledge base"""

    def __init__(self,
                 db_path: str = "./command_knowledge_base",
                 embedding_model: str = "all-MiniLM-L6-v2",
                 chunk_size: int = 500,
                 chunk_overlap: int = 50):

        self.db_path = os.path.abspath(db_path)
        self.chunker = TextChunker(chunk_size, chunk_overlap)

        print(f"Loading embedding model: {embedding_model}")
        self.embedding_model = SentenceTransformer(embedding_model)

        print(f"Initializing ChromaDB at: {self.db_path}")
        os.makedirs(self.db_path, exist_ok=True)

        self.chroma_client = chromadb.PersistentClient(path=self.db_path)

        self.collection = self.chroma_client.get_or_create_collection(
            name="linux_commands",
            metadata={
                "description": "Linux terminal commands knowledge base",
                "embedding_model": embedding_model,
                "chunk_size": chunk_size,
                "chunk_overlap": chunk_overlap
            }
        )

    def _generate_id(self, text: str) -> str:
        """Generate a unique ID for a chunk"""
        return hashlib.sha256(text.encode()).hexdigest()[:32]

    def _batch_embed(self, texts: List[str], batch_size: int = 64) -> List[List[float]]:
        """Generate embeddings in batches"""
        embeddings = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i+batch_size]
            batch_embeddings = self.embedding_model.encode(batch, show_progress_bar=False).tolist()
            embeddings.extend(batch_embeddings)
        return embeddings

    def add_commands(self, commands: List[CommandInfo], batch_size: int = 100):
        """Add commands to the knowledge base"""
        print(f"Processing {len(commands)} commands...")

        all_chunks = []
        for cmd in commands:
            chunks = self.chunker.chunk_documentation(cmd)
            all_chunks.extend(chunks)

        print(f"Created {len(all_chunks)} chunks")

        for i in range(0, len(all_chunks), batch_size):
            batch = all_chunks[i:i+batch_size]

            texts = [c['text'] for c in batch]
            ids = [self._generate_id(t) for t in texts]
            metadatas = [c['metadata'] for c in batch]
            embeddings = self._batch_embed(texts)

            self.collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=texts,
                metadatas=metadatas
            )

            if (i + batch_size) % 500 == 0 or i + batch_size >= len(all_chunks):
                print(f"  Progress: {min(i + batch_size, len(all_chunks))}/{len(all_chunks)} chunks")

        print(f"Knowledge base now contains {self.collection.count()} total chunks")

    def search(self, query: str, n_results: int = 5,
               category: Optional[str] = None,
               command_filter: Optional[str] = None) -> List[Dict]:
        """Search the knowledge base"""
        query_embedding = self.embedding_model.encode([query]).tolist()

        where_filter = {}
        if category:
            where_filter['category'] = category
        if command_filter:
            where_filter['command'] = command_filter

        results = self.collection.query(
            query_embeddings=query_embedding,
            n_results=n_results,
            where=where_filter if where_filter else None,
            include=['documents', 'metadatas', 'distances']
        )

        return [
            {
                'text': doc,
                'metadata': meta,
                'distance': dist,
                'relevance': 1 - dist  # Convert distance to relevance score
            }
            for doc, meta, dist in zip(
                results['documents'][0],
                results['metadatas'][0],
                results['distances'][0]
            )
        ]

    def get_command_doc(self, command_name: str) -> Optional[List[Dict]]:
        """Get all documentation chunks for a specific command"""
        results = self.collection.get(
            where={'command': command_name},
            include=['documents', 'metadatas']
        )

        if not results['documents']:
            return None

        return [
            {'text': doc, 'metadata': meta}
            for doc, meta in zip(results['documents'], results['metadatas'])
        ]

    def list_commands(self, category: Optional[str] = None) -> List[str]:
        """List all commands in the database"""
        where_filter = {'category': category} if category else None
        results = self.collection.get(
            where=where_filter,
            include=['metadatas']
        )

        commands = set()
        for meta in results['metadatas']:
            commands.add(meta['command'])
        return sorted(commands)

    def get_stats(self) -> Dict:
        """Get statistics about the knowledge base"""
        count = self.collection.count()

        all_data = self.collection.get(include=['metadatas'])
        commands = set(m['command'] for m in all_data['metadatas'])
        categories = {}
        sources = {}

        for m in all_data['metadatas']:
            cat = m.get('category', 'unknown')
            src = m.get('source', 'unknown')
            categories[cat] = categories.get(cat, 0) + 1
            sources[src] = sources.get(src, 0) + 1

        return {
            'total_chunks': count,
            'unique_commands': len(commands),
            'categories': categories,
            'sources': sources,
            'db_path': self.db_path
        }


def build_knowledge_base(
    db_path: str = "./command_knowledge_base",
    embedding_model: str = "all-MiniLM-L6-v2",
    max_commands: Optional[int] = None,
    parallel_docs: int = 8,
    chunk_size: int = 500,
    chunk_overlap: int = 50,
    skip_no_doc: bool = False
):
    """Main function to build the knowledge base"""

    print("=" * 70)
    print("  Linux Commands Vector Knowledge Base Builder")
    print("=" * 70)

    # Step 1: Discover commands
    discovery = CommandDiscovery()
    commands_dict = discovery.discover_commands()

    if max_commands:
        commands_dict = dict(list(commands_dict.items())[:max_commands])
        print(f"Limiting to {max_commands} commands for testing")

    # Step 2: Extract documentation
    print("\nExtracting documentation...")
    extractor = DocumentationExtractor(timeout=15)
    commands_info = []
    errors = []

    with ThreadPoolExecutor(max_workers=parallel_docs) as executor:
        futures = {
            executor.submit(extractor.extract_command, name, path): name
            for name, path in commands_dict.items()
        }

        completed = 0
        for future in as_completed(futures):
            cmd_name = futures[future]
            try:
                cmd_info = future.result()
                if not skip_no_doc or cmd_info.source != 'none':
                    commands_info.append(cmd_info)
                completed += 1

                if completed % 100 == 0:
                    print(f"  Processed {completed}/{len(commands_dict)} commands")
            except Exception as e:
                errors.append((cmd_name, str(e)))
                completed += 1

    print(f"\nExtracted documentation for {len(commands_info)} commands")

    man_count = sum(1 for c in commands_info if c.source == 'man')
    help_count = sum(1 for c in commands_info if c.source == 'help')
    info_count = sum(1 for c in commands_info if c.source == 'info')
    none_count = sum(1 for c in commands_info if c.source == 'none')
    print(f"  Man pages: {man_count}")
    print(f"  Info pages: {info_count}")
    print(f"  Help output: {help_count}")
    print(f"  No documentation: {none_count}")

    if errors:
        print(f"  Errors: {len(errors)}")

    # Step 3: Create vector database
    print("\nBuilding vector knowledge base...")
    kb = VectorKnowledgeBase(
        db_path=db_path,
        embedding_model=embedding_model,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap
    )

    kb.add_commands(commands_info)

    # Step 4: Print final stats
    stats = kb.get_stats()
    print("\n" + "=" * 70)
    print("  Knowledge Base Built Successfully!")
    print("=" * 70)
    print(f"  Total chunks: {stats['total_chunks']}")
    print(f"  Unique commands: {stats['unique_commands']}")
    print(f"  Categories: {', '.join(sorted(stats['categories'].keys()))}")
    print(f"  Database location: {stats['db_path']}")
    print("=" * 70)

    return kb


def demo_search(kb: VectorKnowledgeBase, queries: List[str]):
    """Demonstrate searching the knowledge base"""
    print("\n" + "=" * 70)
    print("  Demo: Searching the Knowledge Base")
    print("=" * 70)

    for query in queries:
        print(f"\n>>> Query: {query}")
        print("-" * 50)
        results = kb.search(query, n_results=3)
        for i, result in enumerate(results):
            print(f"\n[{i+1}] {result['metadata']['command']} (relevance: {result['relevance']:.2f})")
            print(f"    Category: {result['metadata']['category']}")
            text_preview = result['text'][:250].replace('\n', ' ')
            print(f"    {text_preview}...")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Build a vector knowledge base for Linux terminal commands",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Build complete knowledge base
  python build_command_kb.py

  # Build with custom settings
  python build_command_kb.py --db-path /data/cmd_kb --chunk-size 600

  # Quick test with limited commands
  python build_command_kb.py --max-commands 100 --demo

  # Search existing database
  python build_command_kb.py --search-only "how to find files"

  # Get documentation for a specific command
  python build_command_kb.py --get-command ls

  # List all commands in database
  python build_command_kb.py --list-commands
"""
    )
    parser.add_argument(
        '--db-path',
        default='./command_knowledge_base',
        help='Path to store the vector database (default: ./command_knowledge_base)'
    )
    parser.add_argument(
        '--embedding-model',
        default='all-MiniLM-L6-v2',
        help='Sentence-transformer model (default: all-MiniLM-L6-v2)'
    )
    parser.add_argument(
        '--max-commands',
        type=int,
        default=None,
        help='Max commands to process (default: all)'
    )
    parser.add_argument(
        '--workers',
        type=int,
        default=8,
        help='Parallel workers for doc extraction (default: 8)'
    )
    parser.add_argument(
        '--chunk-size',
        type=int,
        default=500,
        help='Text chunk size (default: 500)'
    )
    parser.add_argument(
        '--chunk-overlap',
        type=int,
        default=50,
        help='Overlap between chunks (default: 50)'
    )
    parser.add_argument(
        '--demo',
        action='store_true',
        help='Run demo queries after building'
    )
    parser.add_argument(
        '--search-only',
        type=str,
        metavar='QUERY',
        help='Search existing database without rebuilding'
    )
    parser.add_argument(
        '--get-command',
        type=str,
        metavar='CMD',
        help='Get all docs for a specific command'
    )
    parser.add_argument(
        '--list-commands',
        action='store_true',
        help='List all commands in the database'
    )
    parser.add_argument(
        '--stats',
        action='store_true',
        help='Show database statistics'
    )
    parser.add_argument(
        '--skip-no-doc',
        action='store_true',
        help='Skip commands without documentation'
    )

    args = parser.parse_args()

    # Initialize KB for query operations
    if args.search_only or args.get_command or args.list_commands or args.stats:
        kb = VectorKnowledgeBase(
            db_path=args.db_path,
            embedding_model=args.embedding_model
        )

        if args.stats:
            stats = kb.get_stats()
            print("\nDatabase Statistics:")
            print(f"  Total chunks: {stats['total_chunks']}")
            print(f"  Unique commands: {stats['unique_commands']}")
            print("\n  By category:")
            for cat, count in sorted(stats['categories'].items(), key=lambda x: -x[1]):
                print(f"    {cat}: {count}")
            print("\n  By source:")
            for src, count in sorted(stats['sources'].items(), key=lambda x: -x[1]):
                print(f"    {src}: {count}")
            print(f"\n  Database path: {stats['db_path']}")

        elif args.list_commands:
            commands = kb.list_commands()
            print(f"\nCommands in database ({len(commands)}):")
            for cmd in commands:
                print(f"  {cmd}")

        elif args.get_command:
            docs = kb.get_command_doc(args.get_command)
            if docs:
                print(f"\nDocumentation for '{args.get_command}':")
                print("=" * 60)
                for doc in docs:
                    print(doc['text'])
                    print("-" * 60)
            else:
                print(f"\nCommand '{args.get_command}' not found in database")

        elif args.search_only:
            results = kb.search(args.search_only, n_results=5)
            print(f"\nSearch results for: {args.search_only}")
            print("=" * 60)
            for i, result in enumerate(results):
                print(f"\n[{i+1}] {result['metadata']['command']} (relevance: {result['relevance']:.3f})")
                print(f"    Category: {result['metadata']['category']} | Source: {result['metadata']['source']}")
                print(f"    {result['text'][:400]}...")
    else:
        # Build mode
        kb = build_knowledge_base(
            db_path=args.db_path,
            embedding_model=args.embedding_model,
            max_commands=args.max_commands,
            parallel_docs=args.workers,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
            skip_no_doc=args.skip_no_doc
        )

        if args.demo:
            demo_search(kb, [
                "How do I find files by name?",
                "List network connections",
                "Compress a directory into archive",
                "Change file permissions recursively",
                "Monitor CPU and memory usage",
                "Manage systemd services",
            ])
