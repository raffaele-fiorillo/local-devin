# Devin Local — Autonomous Software Engineering Agent

An open-source, fully local alternative to Devin, designed to run directly on your own machine. It uses **Ollama** for language modeling (recommending `qwen2.5-coder:7b`) and supports Docker-isolated execution with a smooth, responsive web interface.

---

## 🚀 Key Features

- **Local & Private:** Everything runs on your machine. No APIs or external AI cloud services are required for reasoning.
- **Interactive Web Interface:** A premium dark-themed UI featuring:
  - Real-time execution logs with visual step-by-step thoughts, tool calls, and outputs.
  - Interactive file explorer with in-browser file preview.
  - Dynamic status indicators for connection and sandbox environment.
- **Docker-Isolated Sandbox:** Automatically isolates code execution inside a Docker container (`python:3.11-slim` by default) to keep your host environment safe. Falls back gracefully to local host execution if Docker is not installed/running.
- **Rich Toolset for the Agent:**
  - `read_file` / `write_file` for directory-safe file operations.
  - `run_command` to compile, install, and execute test commands.
  - `web_search` using DuckDuckGo to query documentation, research, and debug errors.

---

## 🛠️ Architecture Overview

The project is structured as follows:

```
├── agent.py            # Async agent loop, Ollama communication, system prompt, context compression
├── main.py             # FastAPI backend server with WebSocket streaming and workspace tree APIs
├── sandbox.py          # Docker execution isolation manager with local host fallback
├── tools.py            # Tool implementations (file read/write, terminal command, web search)
├── verify_agent.py     # Verification script to test environment, sandbox, tools, and Ollama status
├── requirements.txt    # Python package dependencies
└── static/
    └── index.html      # Responsive frontend SPA (HTML, CSS with premium glassmorphism/dark theme, JS)
```

---

## ⚙️ Requirements

1. **Python 3.10+**
2. **Ollama** installed and running locally. We recommend pulling the default model:
   ```bash
   ollama pull qwen2.5-coder:7b
   ```
3. *(Optional but Recommended)* **Docker Desktop** running to enable isolated sandbox execution.

---

## 🏁 Getting Started

### 1. Install Dependencies

Clone this repository to your computer, open a terminal in the folder, and run:
```bash
pip install -r requirements.txt
```

### 2. Verify Your Setup

Run the built-in verification script to make sure the sandbox, file tools, search, and Ollama are working:
```bash
python verify_agent.py
```

### 3. Launch the Server

Start the FastAPI application:
```bash
python main.py
```
By default, the server will start on `http://127.0.0.1:8000`.

### 4. Use the Interface

1. Open your browser and navigate to `http://127.0.0.1:8000`.
2. Select your preferred local model (e.g., `qwen2.5-coder:7b`).
3. Describe a task in the **Task / Prompt** field (e.g., *"Create a Python script that calculates the first 10 Fibonacci numbers and saves them to a file named fib.txt"*).
4. Click **Launch Agent** and watch the agent plan, code, run, search, and verify its progress in real-time.

---

## 🛡️ Sandbox & Security Note

- If **Docker** is active, commands run by the agent are isolated in a temporary Docker container, which maps the workspace folder to `/workspace`.
- If Docker is **not** active, the backend defaults to **local execution**. In this mode, commands requested by the agent (e.g., `run_command`) run directly on your host machine under the permissions of the terminal session. Use caution when running untrusted prompts in local mode.
