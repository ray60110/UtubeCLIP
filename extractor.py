import os
import sys
import time
import subprocess
from pathlib import Path
from typing import Callable, Optional, Dict, Any

import yt_dlp
from yt_dlp.networking.impersonate import ImpersonateTarget
from yt_dlp.utils import download_range_func, DownloadError

import utils

class ExtractorLogger:
    """Custom logger to silence yt-dlp's standard output and capture errors."""
    def __init__(self, log_callback: Optional[Callable[[str, str], None]] = None):
        self.log_callback = log_callback

    def debug(self, msg: str):
        # Only forward debug messages if a callback is registered
        if self.log_callback:
            self.log_callback("debug", msg)

    def warning(self, msg: str):
        if self.log_callback:
            self.log_callback("warning", msg)
        else:
            print(f"[Warning] {msg}", file=sys.stderr)

    def error(self, msg: str):
        if self.log_callback:
            self.log_callback("error", msg)
        else:
            print(f"[Error] {msg}", file=sys.stderr)


class ClipExtractor:
    def __init__(
        self,
        url: str,
        start_time: float,
        end_time: float,
        output_dir: Optional[Path] = None,
        cookie_browser: Optional[str] = "chrome",
        cookie_file: Optional[Path] = None,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        log_callback: Optional[Callable[[str, str], None]] = None
    ):
        self.url = url
        self.start_time = start_time
        self.end_time = end_time
        self.output_dir = output_dir or utils.get_default_download_dir()
        self.cookie_browser = cookie_browser
        self.cookie_file = cookie_file
        self.progress_callback = progress_callback
        self.log_callback = log_callback
        
        # Ensure environments and paths are set up
        utils.setup_environment_paths()
        
        self.video_title = "youtube_video"
        self.video_id = "unknown"
        self.video_duration = 0.0
        
        # Fetch metadata first
        self._fetch_metadata()

    def _fetch_metadata(self):
        """Fetch basic video information like title and duration."""
        ydl_opts = self._build_base_opts()
        # Avoid downloading formats during metadata extraction
        ydl_opts["extract_flat"] = False
        ydl_opts["playlistitems"] = "1"
        
        if self.log_callback:
            self.log_callback("info", "Fetching video metadata from YouTube...")
            
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            try:
                info = ydl.extract_info(self.url, download=False)
                self.video_title = info.get("title", "youtube_video")
                self.video_id = info.get("id", "unknown")
                self.video_duration = float(info.get("duration", 0.0))
                
                # Sanitize title for file usage
                self.video_title = "".join(c for c in self.video_title if c.isalnum() or c in "._- ").strip()
                if self.log_callback:
                    self.log_callback("info", f"Connected: '{self.video_title}' (Duration: {utils.format_duration(self.video_duration)})")
            except Exception as e:
                raise RuntimeError(f"Failed to fetch video metadata: {e}")

        # Validate start and end times
        if self.start_time >= self.video_duration:
            raise ValueError(f"Start time ({self.start_time}s) is greater than video duration ({self.video_duration}s)")
        if self.end_time > self.video_duration:
            if self.log_callback:
                self.log_callback("warning", f"End time ({self.end_time}s) exceeds video duration. Clamping to {self.video_duration}s.")
            self.end_time = self.video_duration
        if self.start_time >= self.end_time:
            raise ValueError(f"Start time ({self.start_time}s) must be less than end time ({self.end_time}s)")

    def _build_base_opts(self) -> Dict[str, Any]:
        """Build the base yt-dlp configurations with SABR bypasses."""
        opts = {
            "logger": ExtractorLogger(self.log_callback),
            "noprogress": True, # We use our own progress hooks
            "socket_timeout": 30,
            "retries": 5,
            "fragment_retries": 10,
            "ignoreerrors": False,
            # SABR Bypass 1: Impersonate Chrome via curl_cffi
            "impersonate": ImpersonateTarget.from_str("chrome"),
            # SABR Bypass 2: Specific extractor options to force browser player clients
            "extractor_args": {
                "youtube": {
                    "player_client": ["default", "-android_sdkless"],
                }
            },
        }
        
        # SABR Bypass 3: Inject cookies
        if self.cookie_file and self.cookie_file.is_file():
            opts["cookiefile"] = str(self.cookie_file)
            if self.log_callback:
                self.log_callback("info", f"Loading cookies from file: {self.cookie_file.name}")
        elif self.cookie_browser:
            opts["cookiesfrombrowser"] = (self.cookie_browser,)
            if self.log_callback:
                self.log_callback("info", f"Injecting cookies from browser: {self.cookie_browser}")
                
        return opts

    def _progress_hook(self, d: Dict[str, Any]):
        """Internal callback to handle and clean download metrics."""
        if not self.progress_callback:
            return
            
        metrics = {
            "status": d.get("status"),
            "filename": d.get("filename"),
            "downloaded_bytes": d.get("downloaded_bytes", 0),
            "total_bytes": d.get("total_bytes") or d.get("total_bytes_estimate", 0),
            "speed": d.get("speed", 0.0),
            "eta": d.get("eta", 0.0),
        }
        
        # Calculate percentage
        if metrics["total_bytes"] > 0:
            metrics["percent"] = (metrics["downloaded_bytes"] / metrics["total_bytes"]) * 100
        else:
            metrics["percent"] = 0.0
            
        self.progress_callback(metrics)

    def extract_clip(self) -> Path:
        """
        Extract the video clip. Tries Direct Range Mode first.
        If it fails, automatically falls back to Full Download + Cut Mode.
        """
        output_filename = f"{self.video_title}_{utils.format_duration(self.start_time).replace(':', '_')}_{utils.format_duration(self.end_time).replace(':', '_')}.mp4"
        final_output_path = self.output_dir / output_filename
        
        # 1. Try Direct Range Mode
        try:
            if self.log_callback:
                self.log_callback("info", "--- Attempting Mode 1: Direct Range Extraction (Fast) ---")
            self._download_direct_range(final_output_path)
            if final_output_path.is_file():
                if self.log_callback:
                    self.log_callback("success", f"Mode 1 Succeeded! Clip saved directly to: {final_output_path}")
                return final_output_path
        except Exception as e:
            if self.log_callback:
                self.log_callback("warning", f"Mode 1 Direct Range download failed: {e}")
                self.log_callback("info", "Bypassing chunk limits... Switching to robust Mode 2.")

        # 2. Fallback to Full Download + Local Cut Mode
        if self.log_callback:
            self.log_callback("info", "--- Attempting Mode 2: Sequential Full Download + Local Cut (Ultra-Robust) ---")
            
        temp_full_file = self.output_dir / f"temp_{self.video_id}_full.mp4"
        try:
            self._download_full_video(temp_full_file)
            self._cut_video_locally(temp_full_file, final_output_path)
            if final_output_path.is_file():
                if self.log_callback:
                    self.log_callback("success", f"Mode 2 Succeeded! Clip saved to: {final_output_path}")
                return final_output_path
            else:
                raise RuntimeError("Local FFmpeg cut failed to generate output file.")
        except Exception as e:
            if self.log_callback:
                self.log_callback("error", f"Mode 2 Full Download + Cut failed: {e}")
            raise RuntimeError(f"All extraction modes failed. YouTube SABR blocking remains active. Details: {e}")
        finally:
            # Clean up temp file
            if temp_full_file.is_file():
                try:
                    os.remove(temp_full_file)
                except OSError:
                    pass

    def _download_direct_range(self, output_path: Path):
        """Download range directly from YouTube stream."""
        ydl_opts = self._build_base_opts()
        
        # Direct Range specific settings
        ydl_opts.update({
            # Force mp4 and high quality streams
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            # Download range selection
            "download_ranges": download_range_func(None, [(self.start_time, self.end_time)]),
            "force_keyframes_at_cuts": True,
            "outtmpl": str(output_path),
            "progress_hooks": [self._progress_hook],
        })
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([self.url])

    def _download_full_video(self, output_path: Path):
        """Download the full video using sequential segments (matches standard player)."""
        ydl_opts = self._build_base_opts()
        
        ydl_opts.update({
            # Request pre-merged mp4 or merge high quality streams
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": str(output_path),
            "progress_hooks": [self._progress_hook],
        })
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([self.url])

    def _cut_video_locally(self, input_path: Path, output_path: Path):
        """Utilize FFmpeg to cut the downloaded full video with frame-accuracy."""
        if self.log_callback:
            self.log_callback("info", f"Clipping local video with FFmpeg: {utils.format_duration(self.start_time)} -> {utils.format_duration(self.end_time)}")
            
        start_str = str(self.start_time)
        duration_str = str(self.end_time - self.start_time)
        
        # Frame-accurate cut with libx264 re-encoding (guarantees perfect sync)
        cmd = [
            "ffmpeg",
            "-y",
            "-ss", start_str,
            "-t", duration_str,
            "-i", str(input_path),
            "-c:v", "libx264",
            "-c:a", "aac",
            "-preset", "veryfast",
            "-crf", "22",
            str(output_path)
        ]
        
        try:
            # Run FFmpeg, redirect stderr to capture errors if any
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True
            )
        except subprocess.CalledProcessError as e:
            if self.log_callback:
                self.log_callback("error", f"FFmpeg cut error output: {e.stderr}")
            raise RuntimeError(f"FFmpeg cutting failed with exit code {e.returncode}: {e.stderr}")
