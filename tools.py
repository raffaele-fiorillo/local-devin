import os
import requests
from sandbox import DockerSandbox

class ToolManager:
    def __init__(self, workspace_dir=None, use_docker=False):
        self.workspace_dir = os.path.abspath(workspace_dir or os.getcwd())
        self.sandbox = DockerSandbox(workspace_dir=self.workspace_dir, use_docker=use_docker)

    def write_file(self, path: str, content: str) -> str:
        """Writes content to a file at the specified path (relative to the workspace).

        Automatically decodes literal escape sequences (e.g. '\\n', '\\t') that LLMs
        sometimes produce as raw text instead of real control characters.
        """
        safe_path = self._get_safe_path(path)
        try:
            # Decode literal escape sequences emitted by LLMs (e.g. '\n' -> newline)
            if "\\n" in content or "\\t" in content:
                try:
                    content = content.encode("utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
                except Exception:
                    # Fallback: simple replacement so the file is at least readable
                    content = (
                        content
                        .replace("\\n", "\n")
                        .replace("\\t", "\t")
                        .replace("\\r", "\r")
                        .replace("\\\\", "\\")
                        .replace('\\"', '"')
                    )
            os.makedirs(os.path.dirname(safe_path), exist_ok=True)
            with open(safe_path, "w", encoding="utf-8") as f:
                f.write(content)
            return f"Success: File successfully written to {path}"
        except Exception as e:
            return f"Error: Unable to write to {path} ({str(e)})"

    def read_file(self, path: str) -> str:
        """Reads the content of a file at the specified path (relative to the workspace)."""
        safe_path = self._get_safe_path(path)
        if not os.path.exists(safe_path):
            return f"Error: File not found at {path}"
        try:
            with open(safe_path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception as e:
            return f"Error: Unable to read file at {path} ({str(e)})"

    def run_command(self, command: str) -> str:
        """Runs a shell command in the execution sandbox."""
        result = self.sandbox.run_command(command)
        output = ""
        if result.get("stdout"):
            output += f"--- STDOUT ---\n{result['stdout']}\n"
        if result.get("stderr"):
            output += f"--- STDERR ---\n{result['stderr']}\n"
        output += f"Exit code: {result['exit_code']}"
        return output

    def web_search(self, query: str) -> str:
        """Searches the web using Mojeek (primary) with DuckDuckGo Instant Answer JSON API (fallback) and returns top results."""
        from bs4 import BeautifulSoup
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        # 1. Primary: Mojeek Search (returns actual crawl-based web results)
        try:
            mojeek_url = "https://www.mojeek.com/search"
            response = requests.get(
                mojeek_url,
                params={"q": query},
                headers=headers,
                timeout=8
            )
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "html.parser")
                results = []
                # Mojeek stores standard results in .results-standard li elements
                for li in soup.select(".results-standard li"):
                    title_el = li.select_one("h2 a") or li.select_one("a.title")
                    snippet_el = li.select_one("p.s")
                    if title_el:
                        title = title_el.text.strip()
                        url = title_el.get("href", "").strip()
                        snippet = snippet_el.text.strip() if snippet_el else ""
                        if title and url:
                            results.append(f"Title: {title}\nURL: {url}\nSnippet: {snippet}\n")
                    if len(results) >= 5:
                        break
                
                if results:
                    return "\n".join(results)
        except Exception:
            pass # Fallback to DuckDuckGo if Mojeek fails or times out

        # 2. Fallback: DuckDuckGo Instant Answer JSON API
        try:
            response = requests.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
                headers=headers,
                timeout=8
            )
            if response.status_code != 200:
                return f"Error: Unable to fetch search results (Status code: {response.status_code})"

            data = response.json()
            results = []

            # Abstract (Wikipedia / main entity result)
            abstract = data.get("AbstractText", "").strip()
            abstract_url = data.get("AbstractURL", "").strip()
            abstract_source = data.get("AbstractSource", "").strip()
            if abstract and abstract_url:
                results.append(f"Title: {abstract_source or 'Overview'}\nURL: {abstract_url}\nSnippet: {abstract}\n")

            # Direct results (e.g. official site)
            for item in data.get("Results", []):
                title = item.get("Text", "").strip()
                url = item.get("FirstURL", "").strip()
                if title and url and not url.startswith("https://duckduckgo.com"):
                    results.append(f"Title: {title}\nURL: {url}\nSnippet: \n")
                if len(results) >= 5:
                    break

            # Related Topics to fill up to 5 results
            for topic in data.get("RelatedTopics", []):
                if len(results) >= 5:
                    break
                if "Topics" in topic:
                    for sub in topic.get("Topics", []):
                        if len(results) >= 5:
                            break
                        url = sub.get("FirstURL", "").strip()
                        text = sub.get("Text", "").strip()
                        if url and text and not url.startswith("https://duckduckgo.com"):
                            parts = text.split(" - ", 1)
                            title = parts[0] if len(parts) > 1 else text
                            snippet = parts[1] if len(parts) > 1 else ""
                            results.append(f"Title: {title}\nURL: {url}\nSnippet: {snippet}\n")
                else:
                    url = topic.get("FirstURL", "").strip()
                    text = topic.get("Text", "").strip()
                    if url and text and not url.startswith("https://duckduckgo.com"):
                        parts = text.split(" - ", 1)
                        title = parts[0] if len(parts) > 1 else text
                        snippet = parts[1] if len(parts) > 1 else ""
                        results.append(f"Title: {title}\nURL: {url}\nSnippet: {snippet}\n")

            if not results:
                return f"No results found for query: '{query}'. Try rephrasing your search."
            return "\n".join(results)
        except Exception as e:
            return f"Error running web search: {str(e)}"

    def _get_safe_path(self, path: str) -> str:
        normalized = os.path.normpath(path)
        if os.path.isabs(normalized):
            # Strip drive letter and absolute root slash to treat as workspace relative
            drive, path_tail = os.path.splitdrive(normalized)
            if path_tail.startswith(os.sep):
                path_tail = path_tail.lstrip(os.sep)
            normalized = path_tail
        
        resolved = os.path.abspath(os.path.join(self.workspace_dir, normalized))
        if not resolved.startswith(self.workspace_dir):
            # Prevent directory traversal
            filename = os.path.basename(normalized)
            resolved = os.path.abspath(os.path.join(self.workspace_dir, filename))
        return resolved

# Schemas for Ollama tool calling
OLLAMA_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create a new file or write content to a file at a specific path inside the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path to the file inside the workspace."
                    },
                    "content": {
                        "type": "string",
                        "description": "The exact string content to write to the file."
                    }
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of an existing file at a specific path inside the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path to the file inside the workspace."
                    }
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Execute a shell command inside the workspace sandbox environment (e.g. installing dependencies, running scripts, running tests).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to execute."
                    }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web using DuckDuckGo to find information, docs, or research libraries.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query."
                    }
                },
                "required": ["query"]
            }
        }
    }
]
