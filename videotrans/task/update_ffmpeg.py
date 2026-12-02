"""
# License

This script for downloading/updating ffmpeg was created by Thiago Ramos.
Contact: thiagojramos@outlook.com

The ffmpeg executables (ffmpeg.exe and ffprobe.exe) are created and maintained by the FFmpeg developers.
For more information, visit the FFmpeg GitHub repository: https://github.com/BtbN/FFmpeg-Builds

This script is provided "as is", without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and noninfringement. In no event shall the authors be liable for any claim, damages, or other liability, whether in an action of contract, tort, or otherwise, arising from, out of, or in connection with the script or the use or other dealings in the script.
"""

import os
import shutil
import zipfile

import requests

# Gets the current script's directory
script_dir = os.path.dirname(os.path.abspath(__file__))

# Defines the destination directory and temporary directory relative to the script directory
dest_dir = os.path.join(script_dir, "..", "..", "ffmpeg")
temp_dir = os.path.join(dest_dir, "temp_ffmpeg")
os.makedirs(dest_dir, exist_ok=True)

# GitHub API URL to get the latest ffmpeg version
api_url = "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest"
response = requests.get(api_url)
latest_release = response.json()
latest_version = latest_release["tag_name"]
# BtbN only keeps the last few release branches; n7.0 is gone. Prefer 8.1, else the newest win64-gpl build.
import re
# Names changed over time (ffmpeg-n8.1-latest-win64-gpl-8.1.zip, ffmpeg-n8.1.4-win64-gpl-8.1.zip,
# ffmpeg-n9.1-7-g<sha>-win64-gpl-9.1.zip): only the release branch at the end is relied on.
_BRANCH = re.compile(r"^ffmpeg-n\d[\w.\-]*-win64-gpl-(\d+)\.(\d+)\.zip$")
_assets = [a for a in latest_release.get("assets", []) if _BRANCH.match(a["name"])]
_preferred = [a for a in _assets if _BRANCH.match(a["name"]).groups() == ("8", "1")]
if not _assets:
    raise SystemExit("No win64-gpl ffmpeg build found on BtbN/FFmpeg-Builds")
_asset = _preferred[0] if _preferred else sorted(
    _assets, key=lambda a: tuple(int(x) for x in _BRANCH.match(a["name"]).groups()))[-1]
download_url = _asset["browser_download_url"]
_folder = _asset["name"][:-len(".zip")]

# Destination path for the download
zip_path = os.path.join(dest_dir, "ffmpeg.zip")

# Download the zip file
print("Downloading ffmpeg.zip...")
with requests.get(download_url, stream=True) as r:
    r.raise_for_status()
    with open(zip_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=8192):
            f.write(chunk)

# Extract the contents of the zip file
print("Extracting the contents of ffmpeg.zip...")
with zipfile.ZipFile(zip_path, "r") as zip_ref:
    zip_ref.extractall(temp_dir)

# Paths to the binaries within the extracted zip file
ffmpeg_exe = os.path.join(temp_dir, _folder, "bin", "ffmpeg.exe")
ffprobe_exe = os.path.join(temp_dir, _folder, "bin", "ffprobe.exe")

# Checks if the files already exist and removes them if necessary
if os.path.exists(os.path.join(dest_dir, "ffmpeg.exe")):
    print("Removing existing ffmpeg.exe file...")
    os.remove(os.path.join(dest_dir, "ffmpeg.exe"))
if os.path.exists(os.path.join(dest_dir, "ffprobe.exe")):
    print("Removing existing ffprobe.exe file...")
    os.remove(os.path.join(dest_dir, "ffprobe.exe"))

# Moves the new binaries to the destination directory
print("Moving new binaries to the destination directory...")
shutil.move(ffmpeg_exe, os.path.join(dest_dir, "ffmpeg.exe"))
shutil.move(ffprobe_exe, os.path.join(dest_dir, "ffprobe.exe"))

# Clean up temporary files
print("Cleaning up temporary files...")
os.remove(zip_path)
shutil.rmtree(temp_dir)

print("Download, extraction, and replacement completed!")
