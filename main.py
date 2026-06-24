import os
import json
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import HTMLResponse, JSONResponse
import uvicorn
from agent import DevinAgent

app = FastAPI(
    title="Open Devin Local",
    description="An open-source, local alternative to Devin, powered by Ollama and Qwen2.5-Coder."
)

# Mount static files folder if it exists
static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir, exist_ok=True)

# Determine workspace directory (where the server is run from)
WORKSPACE_DIR = os.path.abspath(os.getcwd())

# Global configuration for sandbox mode (can be 'local' or 'docker')
SANDBOX_MODE = "docker"


# File extensions that are safe to read as text
TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".json",
    ".md", ".txt", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".sh",
    ".bat", ".ps1", ".env", ".gitignore", ".dockerfile", ".xml",
    ".csv", ".sql", ".rs", ".go", ".java", ".c", ".cpp", ".h",
    ".rb", ".php", ".swift", ".kt", ".r", ".m", ".scala", ".lua"
}

# Directories to exclude from the file tree
EXCLUDED_DIRS = {
    "__pycache__", ".git", "node_modules", ".venv", "venv", "myenv",
    ".idea", ".vscode", "dist", "build", ".next", ".nuxt"
}



@app.get("/")
async def get_index():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Devin Local Frontend Not Found</h1><p>Please create index.html in the static/ folder.</p>")


@app.get("/api/status")
async def get_status():
    """Returns server status and sandbox mode."""
    return JSONResponse({
        "status": "online",
        "sandbox_mode": SANDBOX_MODE,
        "workspace_dir": WORKSPACE_DIR
    })


@app.post("/api/sandbox/mode")
async def set_sandbox_mode(mode: str = Query(...)):
    global SANDBOX_MODE
    if mode in ["local", "docker"]:
        SANDBOX_MODE = mode
        return JSONResponse({"status": "ok", "sandbox_mode": SANDBOX_MODE})
    return JSONResponse({"error": "Invalid sandbox mode"}, status_code=400)


@app.get("/api/workspace/tree")
async def get_workspace_tree():
    """Returns a recursive JSON tree of the workspace directory."""
    def build_tree(path: Path, depth: int = 0) -> dict:
        if depth > 5:
            return None
        name = path.name
        if path.is_dir():
            if name in EXCLUDED_DIRS:
                return None
            children = []
            try:
                for child in sorted(path.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
                    node = build_tree(child, depth + 1)
                    if node is not None:
                        children.append(node)
            except PermissionError:
                pass
            return {"name": name, "type": "dir", "children": children}
        else:
            size = 0
            try:
                size = path.stat().st_size
            except Exception:
                pass
            return {
                "name": name,
                "type": "file",
                "size": size,
                "ext": path.suffix.lower()
            }

    tree = build_tree(Path(WORKSPACE_DIR))
    return JSONResponse(tree)


@app.get("/api/workspace/file")
async def get_file_content(path: str = Query(...)):
    """Returns the content of a file in the workspace."""
    # Security: resolve and ensure within workspace
    try:
        requested = Path(os.path.normpath(os.path.join(WORKSPACE_DIR, path))).resolve()
        workspace_path = Path(WORKSPACE_DIR).resolve()
        if not requested.is_relative_to(workspace_path):
            return JSONResponse({"error": "Access denied: path outside workspace."}, status_code=403)
        if not requested.exists():

            return JSONResponse({"error": "File not found."}, status_code=404)
        if not requested.is_file():
            return JSONResponse({"error": "Path is not a file."}, status_code=400)

        ext = requested.suffix.lower()
        if ext not in TEXT_EXTENSIONS:
            size = requested.stat().st_size
            return JSONResponse({"content": f"[Binary file — {size} bytes]", "binary": True})

        with open(requested, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return JSONResponse({"content": content, "binary": False})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    agent_task = None
    try:
        # Expect payload: {"task": "...", "model": "qwen2.5-coder:7b"}
        message = await websocket.receive_text()
        data = json.loads(message)
        task = data.get("task")
        model = data.get("model", "qwen2.5-coder:7b")

        if not task:
            await websocket.send_json({"type": "error", "content": "Error: Task was empty."})
            return

        # Emit sandbox mode upfront so the frontend can display it
        await websocket.send_json({
            "type": "status",
            "content": f"Sandbox mode: {'Docker (Isolated)' if SANDBOX_MODE == 'docker' else 'Local Host (Unsandboxed)'}",
            "sandbox_mode": SANDBOX_MODE
        })

        # Instantiate agent
        agent = DevinAgent(model=model, workspace_dir=WORKSPACE_DIR, use_docker=(SANDBOX_MODE == "docker"))

        # Run async agent loop and stream results to client
        async for event in agent.run(task):
            await websocket.send_json(event)

    except WebSocketDisconnect:
        print("WebSocket client disconnected (agent stopped).")
    except Exception as e:
        print(f"Exception in WebSocket handler: {e}")
        try:
            await websocket.send_json({"type": "error", "content": f"Server crash: {str(e)}"})
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


if __name__ == "__main__":
    # reload=False: the auto-reloader kills active WebSocket sessions whenever
    # the agent creates or edits a file in the workspace directory.
    # Restart the server manually if you change the source code.
    uvicorn.run(
        "main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )

