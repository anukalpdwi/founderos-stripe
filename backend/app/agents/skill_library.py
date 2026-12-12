import os
import sys
import subprocess
from typing import List, Dict, Optional
import pydantic
import asyncio
import logging

logger = logging.getLogger("skill_library")

# Path to the library of skills
SKILLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills")

def _parse_yaml_frontmatter(content: str) -> dict:
    """Extract simple YAML frontmatter (description) from top of SKILL.md"""
    # Ex:
    # ---
    # description: Does X, Y, and Z
    # ---
    metadata = {}
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) == 3:
            frontmatter = parts[1].strip()
            for line in frontmatter.split("\n"):
                if ":" in line:
                    k, v = line.split(":", 1)
                    metadata[k.strip()] = v.strip()
    return metadata

def scan_skills_directory() -> str:
    """
    Returns a unified string describing all available skills and what they do.
    Used by Meta-Agents (like Jarvis) to quickly read headers without blowing up tokens.
    """
    if not os.path.exists(SKILLS_DIR):
        return "No skills directory found."
    
    summary = []
    
    for category in os.listdir(SKILLS_DIR):
        cat_path = os.path.join(SKILLS_DIR, category)
        if not os.path.isdir(cat_path):
            continue
            
        for skill_name in os.listdir(cat_path):
            skill_folder = os.path.join(cat_path, skill_name)
            skill_md_path = os.path.join(skill_folder, "SKILL.md")
            
            if os.path.isfile(skill_md_path):
                with open(skill_md_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    
                meta = _parse_yaml_frontmatter(content)
                desc = meta.get("description", "No description provided.")
                
                summary.append(f"Skill: {category}/{skill_name}\nDescription: {desc}\n")
                
    if not summary:
        return "Skill library is empty."
        
    return "\n".join(summary)


def read_skill_details(category: str, skill_name: str) -> str:
    """
    Returns the full, dense instructions (SOP) contained within a SKILL.md file.
    Only call this when you have explicitly decided to execute this particular skill.
    """
    skill_md_path = os.path.join(SKILLS_DIR, category, skill_name, "SKILL.md")
    
    if not os.path.exists(skill_md_path):
        return f"Error: The skill '{category}/{skill_name}' does not exist."
        
    with open(skill_md_path, "r", encoding="utf-8") as f:
        return f.read()

def execute_skill_script(category: str, skill_name: str, script_name: str, args: List[str]) -> str:
    """
    Provides a safe sandbox for executing the modular scripts associated with a skill.
    E.g., execute_skill_script("outreach", "draft_cold_email", "generate_hooks.py", ["--person_name", "Anukalp", "--role", "CEO", "--company_name", "Stripe"])
    """
    script_path = os.path.join(SKILLS_DIR, category, skill_name, "scripts", script_name)
    
    if not os.path.exists(script_path):
        return f"Error: Script '{script_path}' not found."
        
    if not script_name.endswith(".py"):
        return f"Error: Only Python (.py) scripts are permitted for execution via this tool."

    try:
        # Construct the execution command, safely casting args to strings
        safe_args = [str(a) if a is not None else "" for a in args]
        cmd = [sys.executable, script_path] + safe_args
        
        # Execute securely. Only allowing standard out.
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout
        
    except subprocess.CalledProcessError as e:
        return f"Error executing script {script_name}. Exit code: {e.returncode}\nStdout: {e.stdout}\nStderr: {e.stderr}"
    except Exception as e:
        return f"System error executing script: {str(e)}"

async def execute_skill_script_async(category: str, skill_name: str, script_name: str, args: List[str], callback=None) -> str:
    """
    Async execution of skill script, streaming stdout to an optional callback.
    Returns the full stdout string.
    """
    script_path = os.path.join(SKILLS_DIR, category, skill_name, "scripts", script_name)
    if not os.path.exists(script_path):
        return f"Error: Script '{script_path}' not found."
    
    safe_args = [str(a) if a is not None else "" for a in args]
    cmd = [sys.executable, "-u", script_path] + safe_args

    import threading
    import queue
    
    q = queue.Queue()
    
    def run_process():
        try:
            process = subprocess.Popen(
                cmd, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.PIPE, 
                text=True, 
                bufsize=1, 
                universal_newlines=True
            )
            
            def read_stderr():
                if process.stderr:
                    for line in process.stderr:
                        q.put(("stderr", line))
            
            stderr_thread = threading.Thread(target=read_stderr)
            stderr_thread.start()

            # Read stdout line by line as it is produced
            if process.stdout:
                for line in process.stdout:
                    q.put(("stdout", line))
                    
            # Wait for it to finish
            process.wait()
            stderr_thread.join()
        except Exception as e:
            q.put(("error", str(e)))
        finally:
            q.put(("done", None))

    thread = threading.Thread(target=run_process)
    thread.start()
    
    stdout_chunks = []
    
    while True:
        try:
            msg_type, line = q.get_nowait()
            if msg_type == "done":
                break
            elif msg_type == "stdout":
                stdout_chunks.append(line)
                if callback:
                    await callback(line.strip())
            elif msg_type == "stderr":
                logger.warning(f"Skill script stderr: {line.strip()}")
            elif msg_type == "error":
                logger.error(f"Skill script error: {line}")
        except queue.Empty:
            await asyncio.sleep(0.05)
            
    thread.join()
    return "".join(stdout_chunks)
