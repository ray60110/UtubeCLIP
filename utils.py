import os
import re
import sys
from pathlib import Path

def setup_environment_paths():
    """
    Dynamically find homebrew paths on macOS and add them to the process PATH.
    This ensures yt-dlp can locate 'deno' and 'ffmpeg' automatically.
    """
    homebrew_bin = "/opt/homebrew/bin"
    current_path = os.environ.get("PATH", "")
    
    # Prepend homebrew path if it exists and is not already first
    if os.path.isdir(homebrew_bin) and not current_path.startswith(homebrew_bin):
        os.environ["PATH"] = f"{homebrew_bin}:{current_path}"
        
    # Also add standard path locations just in case
    extra_paths = ["/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    for p in extra_paths:
        if os.path.isdir(p) and p not in os.environ["PATH"]:
            os.environ["PATH"] = f"{os.environ['PATH']}:{p}"

def parse_timestamp(ts_str: str) -> float:
    """
    Parse a timestamp string into seconds (float).
    Supports:
      - Seconds: "150", "150.5"
      - MM:SS: "02:30", "2:30"
      - HH:MM:SS: "01:02:30", "1:02:30"
    """
    if not ts_str:
        raise ValueError("Timestamp string cannot be empty")
        
    ts_str = ts_str.strip()
    
    # Check if it's a simple number (integer or float)
    if re.match(r"^\d+(\.\d+)?$", ts_str):
        return float(ts_str)
        
    # Check MM:SS or HH:MM:SS
    parts = ts_str.split(":")
    if len(parts) == 2:
        # MM:SS
        try:
            minutes = int(parts[0])
            seconds = float(parts[1])
            if minutes < 0 or seconds < 0 or seconds >= 60:
                raise ValueError
            return minutes * 60 + seconds
        except ValueError:
            raise ValueError(f"Invalid MM:SS timestamp format: '{ts_str}'")
            
    elif len(parts) == 3:
        # HH:MM:SS
        try:
            hours = int(parts[0])
            minutes = int(parts[1])
            seconds = float(parts[2])
            if hours < 0 or minutes < 0 or minutes >= 60 or seconds < 0 or seconds >= 60:
                raise ValueError
            return hours * 3600 + minutes * 60 + seconds
        except ValueError:
            raise ValueError(f"Invalid HH:MM:SS timestamp format: '{ts_str}'")
            
    else:
        raise ValueError(f"Unsupported timestamp format: '{ts_str}'. Use HH:MM:SS, MM:SS, or seconds.")

def format_duration(seconds: float) -> str:
    """
    Format duration in seconds back to HH:MM:SS or MM:SS string.
    """
    if seconds is None or seconds < 0:
        return "00:00"
        
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = seconds % 60
    
    # If fractional, show two decimal places, else integer
    secs_str = f"{secs:05.2f}" if secs % 1 != 0 else f"{int(secs):02d}"
    
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs_str}"
    else:
        return f"{mins:02d}:{secs_str}"

def get_default_download_dir() -> Path:
    """
    Get the default download directory: ~/Downloads/youtube_clips
    Creates the directory if it does not exist.
    """
    download_dir = Path.home() / "Downloads" / "youtube_clips"
    download_dir.mkdir(parents=True, exist_ok=True)
    return download_dir

def check_dependencies() -> dict:
    """
    Check if required executables and Python libraries are available.
    Returns a dict with status information.
    """
    setup_environment_paths()
    
    import shutil
    ffmpeg_path = shutil.which("ffmpeg")
    deno_path = shutil.which("deno")
    node_path = shutil.which("node")
    
    # Check curl_cffi
    curl_cffi_ok = False
    curl_cffi_err = ""
    try:
        import curl_cffi
        curl_cffi_ok = True
    except Exception as e:
        curl_cffi_err = str(e)
        
    return {
        "ffmpeg": ffmpeg_path,
        "deno": deno_path,
        "node": node_path,
        "js_runtime": deno_path or node_path,
        "curl_cffi": curl_cffi_ok,
        "curl_cffi_error": curl_cffi_err
    }
