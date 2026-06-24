import os
import sys
from sandbox import DockerSandbox
from tools import ToolManager

def test_sandbox():
    print("Testing Local execution...")
    sandbox = DockerSandbox(workspace_dir=os.getcwd())
    res = sandbox.run_command("python --version")
    print("Local Execution Status:", "OK" if res["exit_code"] == 0 else "FAIL")
    print("Local Execution Output:", res)
    return res["exit_code"] == 0


def test_file_tools():
    print("Testing File Read/Write Tools...")
    manager = ToolManager()
    write_res = manager.write_file("test_tmp.txt", "Devin Local local test content")
    print("Write result:", write_res)
    
    read_res = manager.read_file("test_tmp.txt")
    print("Read result:", read_res)
    
    # Cleanup
    if os.path.exists("test_tmp.txt"):
        os.remove("test_tmp.txt")
        
    success = read_res == "Devin Local local test content"
    print("File Tools Status:", "OK" if success else "FAIL")
    return success

def test_search_tool():
    print("Testing Web Search Tool...")
    manager = ToolManager()
    res = manager.web_search("Python language")
    print("Search Result snippet (first 100 chars):", res[:100])
    success = "python" in res.lower() or "programming" in res.lower() or "URL:" in res
    print("Search Status:", "OK" if success else "FAIL")
    return success

def test_ollama_status():
    print("Testing Ollama API connection...")
    import ollama
    try:
        models = ollama.list()
        print("Ollama responsive. Available models:")
        for m in models.get("models", []):
            print(f"- {m.get('model')}")
        return True
    except Exception as e:
        print(f"Ollama connection error: {e}")
        print("Note: Make sure Ollama app is running locally for the full agent loop to function.")
        return False

if __name__ == "__main__":
    print("=== DEVIN LOCAL CLONE VERIFICATION ===")
    sb_ok = test_sandbox()
    file_ok = test_file_tools()
    search_ok = test_search_tool()
    ollama_ok = test_ollama_status()
    
    print("\nVerification Summary:")
    print(f"- Local execution: {'PASSED' if sb_ok else 'FAILED'}")
    print(f"- File tools: {'PASSED' if file_ok else 'FAILED'}")
    print(f"- Search tool: {'PASSED' if search_ok else 'FAILED'}")
    print(f"- Ollama connectivity: {'ONLINE' if ollama_ok else 'OFFLINE (but backend initialized)'}")
    
    if sb_ok and file_ok and search_ok:
        print("\nAll core utility tests PASSED successfully!")
        sys.exit(0)
    else:
        print("\nSome core tests FAILED.")
        sys.exit(1)
