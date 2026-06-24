import json
import asyncio
import os
import ollama
from tools import ToolManager, OLLAMA_TOOLS


class DevinAgent:
    def __init__(self, model="qwen2.5-coder:7b", workspace_dir=None, max_steps=30, context_window_turns=5, use_docker=True):
        self.model = model
        self.workspace_dir = workspace_dir
        self.max_steps = max_steps
        self.context_window_turns = context_window_turns
        self.tools = ToolManager(workspace_dir=self.workspace_dir, use_docker=use_docker)
        self._client = ollama.AsyncClient(
            host=os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        )
        self.system_prompt = (
            "You are an autonomous software engineer. Your goal is to complete the user's task "
            "by writing code, reading files, running terminal commands, and searching the web.\n\n"
            "INSTRUCTIONS:\n"
            "1. Plan your approach step-by-step before acting.\n"
            "2. After writing any code, ALWAYS run it with run_command and inspect the output.\n"
            "3. If a tool call fails or output shows an error, debug it and try again. Never ignore errors.\n"
            "4. ONLY give a final_answer when: (a) the output file or result the user asked for exists on disk, "
            "AND (b) you have confirmed it is correct by reading or running it.\n"
            "5. NEVER stop after a preparatory step (e.g. installing a dependency). Keep going until the full task is done.\n"
            "6. For ALL web scraping tasks: use Python with 'requests' and 'beautifulsoup4'. "
            "NEVER try to use curl, wget, or fetch HTML via web_search — use requests.get() in a Python script.\n"
            "7. Always run terminal commands inside the workspace (current folder is automatically mapped).\n"
            "8. You have four tools: write_file, read_file, run_command, web_search.\n"
            "Never hallucinate that you ran a command or created a file — you MUST call the tool."
        )

    def compress_context(self, messages):
        """
        Compresses context to keep system prompt, initial task, and the last N turns of tool calling.
        """
        if len(messages) <= 4:
            return messages

        system_msg = messages[0]
        initial_task = messages[1]

        # Subsequent messages
        history = messages[2:]

        # Each turn is usually:
        # 1. assistant thought/tool call
        # 2. tool result
        # To maintain pairs, we take the last 2 * context_window_turns messages.
        slice_index = -2 * self.context_window_turns
        truncated_history = history[slice_index:]

        return [system_msg, initial_task] + truncated_history

    async def ensure_model_pulled(self):
        """Checks if model is available locally, otherwise pulls it."""
        try:
            await self._client.show(self.model)
        except Exception:
            yield {"type": "status", "content": f"Model '{self.model}' not found. Pulling model from Ollama library (this might take a few minutes)..."}
            try:
                await self._client.pull(self.model)
                yield {"type": "status", "content": f"Successfully pulled '{self.model}'."}
            except Exception as e:
                yield {"type": "error", "content": f"Failed to pull model '{self.model}': {str(e)}"}
                raise e

    def parse_tool_calls_from_text(self, content: str) -> list:
        """
        Robustly extracts JSON tool calls from assistant message content.
        Looks for markdown JSON code blocks, standalone JSON objects, or embedded JSON,
        with a regex fallback for slightly malformed JSON (e.g. unescaped quotes).
        """
        if not content:
            return []

        import json
        import re

        content_clean = content.strip()

        def is_valid_tool_dict(d):
            if not isinstance(d, dict):
                return False
            name = d.get("name") or d.get("tool")
            args = d.get("arguments") or d.get("args") or d.get("parameters")
            return bool(name and isinstance(args, dict))

        # Attempt 1: Check for JSON code blocks
        code_blocks = re.findall(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL)
        parsed_calls = []
        for block in code_blocks:
            try:
                data = json.loads(block.strip())
                if is_valid_tool_dict(data):
                    name = data.get("name") or data.get("tool")
                    args = data.get("arguments") or data.get("args") or data.get("parameters")
                    parsed_calls.append({"name": name, "arguments": args})
                elif isinstance(data, list):
                    for item in data:
                        if is_valid_tool_dict(item):
                            name = item.get("name") or item.get("tool")
                            args = item.get("arguments") or item.get("args") or item.get("parameters")
                            parsed_calls.append({"name": name, "arguments": args})
            except Exception:
                pass

        if parsed_calls:
            return parsed_calls

        # Attempt 2: Try parsing the whole cleaned content as a single JSON object
        try:
            data = json.loads(content_clean)
            if is_valid_tool_dict(data):
                name = data.get("name") or data.get("tool")
                args = data.get("arguments") or data.get("args") or data.get("parameters")
                return [{"name": name, "arguments": args}]
            elif isinstance(data, list):
                for item in data:
                    if is_valid_tool_dict(item):
                        name = item.get("name") or item.get("tool")
                        args = item.get("arguments") or item.get("args") or item.get("parameters")
                        parsed_calls.append({"name": name, "arguments": args})
                if parsed_calls:
                    return parsed_calls
        except Exception:
            pass

        # Attempt 3: Regex and bracket matching fallback scanner (handles unescaped double quotes inside strings)
        try:
            name_matches = re.finditer(r'"(?:name|tool)"\s*:\s*"([^"]+)"', content_clean)
            regex_calls = []
            for match in name_matches:
                tool_name = match.group(1)
                start_idx = match.start()
                sub = content_clean[start_idx:]
                
                args_match = re.search(r'"(?:arguments|args)"\s*:\s*\{', sub)
                if not args_match:
                    continue
                    
                args_start = args_match.end()
                brace_count = 1
                i = args_start
                while i < len(sub) and brace_count > 0:
                    if sub[i] == '{':
                        brace_count += 1
                    elif sub[i] == '}':
                        brace_count -= 1
                    i += 1
                    
                if brace_count == 0:
                    args_str = sub[args_start:i-1].strip()
                    try:
                        args_dict = json.loads("{" + args_str + "}")
                        regex_calls.append({"name": tool_name, "arguments": args_dict})
                    except Exception:
                        args_dict = {}
                        path_match = re.search(r'"path"\s*:\s*"([^"]+)"', args_str)
                        if path_match:
                            args_dict["path"] = path_match.group(1)
                        cmd_match = re.search(r'"command"\s*:\s*"([^"]+)"', args_str)
                        if cmd_match:
                            args_dict["command"] = cmd_match.group(1)
                        query_match = re.search(r'"query"\s*:\s*"([^"]+)"', args_str)
                        if query_match:
                            args_dict["query"] = query_match.group(1)
                        content_match = re.search(r'"content"\s*:\s*"', args_str)
                        if content_match:
                            content_start = content_match.end()
                            last_quote = args_str.rfind('"')
                            if last_quote > content_start:
                                args_dict["content"] = args_str[content_start:last_quote]
                                try:
                                    args_dict["content"] = bytes(args_dict["content"], "utf-8").decode("unicode_escape")
                                except Exception:
                                    args_dict["content"] = args_dict["content"].replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
                        if args_dict:
                            regex_calls.append({"name": tool_name, "arguments": args_dict})
            if regex_calls:
                return regex_calls
        except Exception:
            pass

        # Attempt 4: Try to find any JSON object in the text by finding { and } (traditional fallback)
        start = content_clean.find('{')
        end = content_clean.rfind('}')
        if start != -1 and end != -1 and end > start:
            json_str = content_clean[start:end+1]
            try:
                data = json.loads(json_str)
                if is_valid_tool_dict(data):
                    name = data.get("name") or data.get("tool")
                    args = data.get("arguments") or data.get("args") or data.get("parameters")
                    return [{"name": name, "arguments": args}]
            except Exception:
                pass

        return []

    async def run(self, task: str):
        """
        Runs the agent loop as an async generator. Yields events of the process.
        """
        yield {"type": "status", "content": "Starting agent execution..."}

        # Ensure model exists
        async for event in self.ensure_model_pulled():
            yield event

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task}
        ]

        step = 1
        done = False

        while step <= self.max_steps and not done:
            # Compress context if it gets too large
            compressed_messages = self.compress_context(messages)

            yield {"type": "status", "content": f"Step {step}/{self.max_steps} — reasoning..."}

            try:
                response = await self._client.chat(
                    model=self.model,
                    messages=compressed_messages,
                    tools=OLLAMA_TOOLS
                )
            except Exception as e:
                yield {"type": "error", "content": f"Ollama communication error: {str(e)}"}
                break

            assistant_message = response.get("message", {})
            content = assistant_message.get("content", "")
            tool_calls = assistant_message.get("tool_calls", [])

            # Fallback parsing of tool calls from content text if tool_calls is empty
            if not tool_calls and content:
                parsed_calls = self.parse_tool_calls_from_text(content)
                if parsed_calls:
                    # Store as plain dicts so the extraction logic below works uniformly
                    tc_list = [
                        {"function": {"name": pc["name"], "arguments": pc["arguments"]}}
                        for pc in parsed_calls
                    ]
                    tool_calls = tc_list

            # Record assistant response in full history.
            # Normalize to a plain dict so Ollama serializes it correctly on
            # the next turn regardless of whether it was a Pydantic object.
            if isinstance(assistant_message, dict):
                messages.append(assistant_message)
            else:
                # Pydantic / dataclass object → convert to dict
                norm_tc = []
                for tc in (assistant_message.tool_calls or []):
                    if isinstance(tc, dict):
                        norm_tc.append(tc)
                    else:
                        norm_tc.append({
                            "function": {
                                "name": tc.function.name,
                                "arguments": dict(tc.function.arguments)
                            }
                        })
                messages.append({
                    "role": "assistant",
                    "content": assistant_message.content or "",
                    "tool_calls": norm_tc if norm_tc else None
                })

            # Yield assistant thoughts/content
            if content:
                yield {"type": "thought", "content": content}

            if tool_calls:
                for tool_call in tool_calls:
                    # Handle both plain dict and Pydantic/dataclass tool call objects
                    if isinstance(tool_call, dict):
                        func_info = tool_call.get("function", {})
                        tool_name = func_info.get("name")
                        tool_args = func_info.get("arguments", {})
                    else:
                        # Pydantic object (native Ollama response)
                        tool_name = tool_call.function.name
                        tool_args = dict(tool_call.function.arguments)

                    yield {
                        "type": "tool_call",
                        "step": step,
                        "tool_name": tool_name,
                        "arguments": tool_args
                    }

                    # Execute tool call in a thread to avoid blocking the event loop
                    tool_output = await self.execute_tool(tool_name, tool_args)

                    yield {
                        "type": "tool_output",
                        "step": step,
                        "tool_name": tool_name,
                        "output": tool_output
                    }

                    # Append tool result to messages
                    messages.append({
                        "role": "tool",
                        "name": tool_name,
                        "content": tool_output
                    })
            else:
                # No tool calls means the model finished reasoning or provided a final response.
                yield {"type": "final_answer", "content": content or "Task finished."}
                done = True

            step += 1

        if step > self.max_steps:
            yield {"type": "status", "content": "Reached maximum steps limit. Stopping execution."}

    async def execute_tool(self, name: str, args: dict) -> str:
        """Executes a tool by name in a separate thread to avoid blocking the async event loop."""
        try:
            if name == "write_file":
                return await asyncio.to_thread(
                    self.tools.write_file, args.get("path"), args.get("content")
                )
            elif name == "read_file":
                return await asyncio.to_thread(
                    self.tools.read_file, args.get("path")
                )
            elif name == "run_command":
                return await asyncio.to_thread(
                    self.tools.run_command, args.get("command")
                )
            elif name == "web_search":
                return await asyncio.to_thread(
                    self.tools.web_search, args.get("query")
                )
            else:
                return f"Error: Tool '{name}' is not supported."
        except Exception as e:
            return f"Error executing tool '{name}': {str(e)}"
