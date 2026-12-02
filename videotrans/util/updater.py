# -*- coding: utf-8 -*-
"""Updates of the Windows build without downloading the whole app again.

Each build publishes, next to its .7z parts:
  pyvideotrans-<variant>-manifest.json  sha256 and size of every file of the app
  pyvideotrans-<variant>-patch.zip      the files that changed since the build before
  pyvideotrans-<variant>-patch.json     {"files": {path: sha256}} of what the zip holds
The installed app has its own manifest (update_manifest.json) and build tag
(update_info.json).  An update downloads only the patch zips that hold the
changed files (one or several, when builds were skipped), unpacks them into
update/staging and, after the app has closed, a small PowerShell script moves
them into place and starts the app again.  When the files cannot be found in
patches (for example after a PyTorch upgrade), the full download is needed.

Folders with the user's data (models, logs, tmp, output) and the settings
files are never touched.
"""
import hashlib
import json
import os
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

INFO_FILE = 'update_info.json'
MANIFEST_FILE = 'update_manifest.json'
UPDATE_DIR = 'update'
BACKUP_DIR = 'update_backup'  # the files an update replaced, to go back to the build before
DEFAULT_REPO = 'donQuijote404/pyvideotrans-vi'
USER_DIRS = ('models/', 'logs/', 'tmp/', 'output/', UPDATE_DIR + '/', BACKUP_DIR + '/')
USER_FILES = {f'videotrans/{n}' for n in ('params.json', 'cfg.json', 'codec.json', 'ass.json', 'languages.json',
                                           'webui_state.json', 'devices.json', 'glossary.txt')}
API = 'https://api.github.com'


def asset_name(variant: str, kind: str) -> str:
    return f'pyvideotrans-{variant}-{kind}'


def is_user_path(rel: str) -> bool:
    rel = rel.replace('\\', '/')
    if rel.startswith(USER_DIRS) or '__pycache__/' in rel or rel.endswith('.pyc'):
        return True
    base = rel[:-4] if rel.endswith('.bak') else rel
    return base in USER_FILES or rel in (INFO_FILE, MANIFEST_FILE) or rel.endswith(('.log', '.tmp'))


def sha256(path, block: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(block), b''):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(root) -> Dict[str, List]:
    """{relative path: [sha256, size]} of the app files under root."""
    root = Path(root)
    out = {}
    for p in sorted(root.rglob('*')):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            if not is_user_path(rel):
                out[rel] = [sha256(p), p.stat().st_size]
    return out


def changed_files(old: Dict[str, List], new: Dict[str, List]) -> Tuple[List[str], List[str]]:
    """(files to fetch, files to delete) to go from old to new."""
    fetch = [p for p, (h, _) in new.items() if p not in old or old[p][0] != h]
    delete = [p for p in old if p not in new and not is_user_path(p)]
    return fetch, delete


def make_patch(dist, new: Dict[str, List], old: Dict[str, List], out_zip, out_json,
               max_bytes: int = 1800 << 20) -> Optional[int]:
    """Zip the files of dist that are new or changed since old. Returns the zip size,
    or None when it would be too big for a release asset."""
    fetch, _ = changed_files(old, new)
    if sum(new[p][1] for p in fetch) > max_bytes * 3:
        return None
    with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in fetch:
            z.write(Path(dist) / p, p)
    size = Path(out_zip).stat().st_size
    if size > max_bytes:
        Path(out_zip).unlink()
        return None
    Path(out_json).write_text(json.dumps({'files': {p: new[p][0] for p in fetch}}), encoding='utf-8')
    return size


# ---------------------------------------------------------------------------
# GitHub releases
# ---------------------------------------------------------------------------
class GitHub:
    def __init__(self, repo: str = DEFAULT_REPO, token: str = '', proxy: Optional[str] = None, timeout: int = 30):
        self.repo, self.token, self.timeout = repo.strip().strip('/'), (token or '').strip(), timeout
        self.proxies = {'http': proxy, 'https': proxy} if proxy else None

    def _headers(self, accept='application/vnd.github+json'):
        h = {'Accept': accept, 'User-Agent': 'pyvideotrans-updater'}
        if self.token:
            h['Authorization'] = f'Bearer {self.token}'
        return h

    def releases(self) -> List[dict]:
        import requests
        r = requests.get(f'{API}/repos/{self.repo}/releases', params={'per_page': 50}, headers=self._headers(),
                         timeout=self.timeout, proxies=self.proxies)
        if r.status_code == 404:
            raise UpdateError('repo_not_found')
        r.raise_for_status()
        # newest first by publish time: the API order follows the tags, not the builds
        rels = [x for x in r.json() if not x.get('draft')]
        return sorted(rels, key=lambda x: x.get('published_at') or x.get('created_at') or '', reverse=True)

    def _get(self, asset: dict, stream=False):
        import requests
        # the API URL works for private repos (with a token) and public ones
        r = requests.get(asset['url'], headers=self._headers('application/octet-stream'), stream=stream,
                         timeout=self.timeout, proxies=self.proxies, allow_redirects=True)
        r.raise_for_status()
        return r

    def json(self, asset: dict):
        return self._get(asset).json()

    def download(self, asset: dict, dest, progress: Optional[Callable[[int, int], None]] = None,
                 stop: Optional[Callable[[], bool]] = None) -> None:
        tmp = Path(str(dest) + '.part')
        total, done = int(asset.get('size') or 0), 0
        with self._get(asset, stream=True) as r, open(tmp, 'wb') as f:
            for chunk in r.iter_content(1 << 20):
                if stop and stop():
                    raise UpdateError('cancelled')
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        os.replace(tmp, dest)


class UpdateError(Exception):
    pass


def _asset(release: dict, name: str) -> Optional[dict]:
    return next((a for a in release.get('assets', []) if a.get('name') == name), None)


# ---------------------------------------------------------------------------
# Checking and staging
# ---------------------------------------------------------------------------
@dataclass
class Plan:
    current: str
    target: str = ''
    notes: str = ''
    page: str = ''
    full: bool = False          # the changed files are not all in patches: download the full build
    fetch: List[str] = field(default_factory=list)
    delete: List[str] = field(default_factory=list)
    patches: List[Tuple[dict, List[str]]] = field(default_factory=list)  # (zip asset, files taken from it)
    manifest: Dict[str, List] = field(default_factory=dict)
    info: dict = field(default_factory=dict)

    @property
    def download_size(self) -> int:
        return sum(int(a.get('size') or 0) for a, _ in self.patches)

    @property
    def available(self) -> bool:
        return bool(self.target)


def local_info(root) -> Optional[dict]:
    try:
        return json.loads((Path(root) / INFO_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def release_notes(body: str) -> str:
    """The "what's new" part of a release text (the part before the install help)."""
    return body.split('\n---\n', 1)[0].strip()


def check(root, gh: GitHub) -> Plan:
    """What it takes to update the app in root to the newest build of its variant."""
    info = local_info(root)
    if not info:
        raise UpdateError('not_updatable')
    variant, tag = info.get('variant', 'gpu'), info.get('tag', '')
    man_name, patch_name, pjson_name = (asset_name(variant, k) for k in ('manifest.json', 'patch.zip', 'patch.json'))
    releases = [r for r in gh.releases() if _asset(r, man_name)]
    plan = Plan(current=tag)
    tags = [r['tag_name'] for r in releases]
    newer = releases[:tags.index(tag)] if tag in tags else \
        [r for r in releases if (r.get('created_at') or '') > (info.get('built') or '')]
    if not newer:
        return plan
    target = newer[0]
    plan.target, plan.page = target['tag_name'], target.get('html_url', '')
    plan.notes = '\n\n'.join(f"### {r['tag_name']}\n{release_notes(r.get('body') or '')}" for r in newer).strip()
    new = gh.json(_asset(target, man_name))['files']
    try:
        old = json.loads((Path(root) / MANIFEST_FILE).read_text(encoding='utf-8'))['files']
    except (OSError, ValueError, KeyError):
        old = {}
    plan.manifest = new
    plan.info = dict(info, tag=plan.target, built=target.get('created_at', ''))
    plan.fetch, plan.delete = changed_files(old, new)
    if not old:
        plan.full = True
        return plan
    left = set(plan.fetch)
    for rel in newer:  # newest first: a file is taken from the latest patch that has its new version
        if not left:
            break
        pzip, pjson = _asset(rel, patch_name), _asset(rel, pjson_name)
        if not pzip or not pjson:
            continue
        has = gh.json(pjson).get('files', {})
        take = sorted(p for p in left if has.get(p) == new[p][0])
        if take:
            plan.patches.append((pzip, take))
            left -= set(take)
    plan.full = bool(left)
    return plan


def stage(root, plan: Plan, gh: GitHub, progress: Optional[Callable[[int, int], None]] = None,
          stop: Optional[Callable[[], bool]] = None) -> Path:
    """Download the patches and unpack the needed files into update/staging (checked by sha256)."""
    if plan.full or not plan.target:
        raise UpdateError('full_needed')
    upd = Path(root) / UPDATE_DIR
    staging = upd / 'staging'
    # the zips, the unpacked files and the backup of the replaced ones
    need = 3 * plan.download_size + (200 << 20)
    if shutil.disk_usage(str(Path(root).resolve().anchor or root)).free < need:
        raise UpdateError('disk_full')
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    total = plan.download_size or 1
    base = 0
    for k, (asset, files) in enumerate(plan.patches):
        zpath = upd / f'patch-{k}.zip'
        gh.download(asset, zpath, (lambda d, t, b=base: progress(b + d, total)) if progress else None, stop)
        base += int(asset.get('size') or 0)
        with zipfile.ZipFile(zpath) as z:
            for rel in files:
                if stop and stop():
                    raise UpdateError('cancelled')
                dest = staging / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(rel) as src, open(dest, 'wb') as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                if sha256(dest) != plan.manifest[rel][0]:
                    raise UpdateError(f'checksum: {rel}')
        zpath.unlink()
    meta = upd / 'meta'
    meta.mkdir(exist_ok=True)
    (meta / MANIFEST_FILE).write_text(json.dumps({'files': plan.manifest}), encoding='utf-8')
    (meta / INFO_FILE).write_text(json.dumps(plan.info, ensure_ascii=False), encoding='utf-8')
    (meta / 'delete.txt').write_text('\n'.join(plan.delete), encoding='utf-8')
    return staging


def pending(root) -> bool:
    """A staged update waits to be applied."""
    upd = Path(root) / UPDATE_DIR
    return (upd / 'meta' / MANIFEST_FILE).is_file() and (upd / 'staging').is_dir()


def backup_info(root) -> Optional[dict]:
    """update_info of the build before the last update, when its files were kept."""
    meta = Path(root) / BACKUP_DIR / 'meta'
    try:
        return json.loads((meta / INFO_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def prepare_rollback(root) -> dict:
    """Stage the kept files of the build before, to be put back by the apply script."""
    root = Path(root)
    info = backup_info(root)
    bak = root / BACKUP_DIR
    if not info or not (bak / 'meta' / MANIFEST_FILE).is_file():
        raise UpdateError('no_backup')
    upd = root / UPDATE_DIR
    shutil.rmtree(upd, ignore_errors=True)
    (upd / 'meta').mkdir(parents=True)
    files = bak / 'files'
    if files.is_dir():
        shutil.move(str(files), str(upd / 'staging'))
    else:
        (upd / 'staging').mkdir()
    for name in (MANIFEST_FILE, INFO_FILE, 'delete.txt'):
        if (bak / 'meta' / name).is_file():
            shutil.copy2(bak / 'meta' / name, upd / 'meta' / name)
    (upd / 'meta' / 'rollback.flag').write_text('1', encoding='utf-8')
    return info


APPLY_PS1 = r'''# pyVideoTrans updater: runs after the app has closed.
$ErrorActionPreference = 'Continue'
$root = '__ROOT__'
$upd = Join-Path $root 'update'
$staging = Join-Path $upd 'staging'
$meta = Join-Path $upd 'meta'
$backup = Join-Path $root '__BACKUP__'
$log = Join-Path $root 'logs\update.log'
New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null
function Say($m) { Add-Content -LiteralPath $log -Value ("{0} {1}" -f (Get-Date -Format s), $m) -Encoding UTF8 }
function AppProcs { Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($root + '\', 'OrdinalIgnoreCase') } }
function Rel($full, $base) { $full.Substring($base.Length + 1) }
Say 'waiting for the app to close'
$deadline = (Get-Date).AddSeconds(90)
while ((AppProcs) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
AppProcs | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1
$rollback = Test-Path -LiteralPath (Join-Path $meta 'rollback.flag')
$deleteList = @()
$delFile = Join-Path $meta 'delete.txt'
if (Test-Path -LiteralPath $delFile) { $deleteList = @(Get-Content -LiteralPath $delFile -Encoding UTF8 | Where-Object { $_ }) }
if (-not $rollback) {
    # keep what the update replaces or deletes, to be able to go back
    Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path (Join-Path $backup 'meta') | Out-Null
    $added = New-Object System.Collections.Generic.List[string]
    $keep = @(Get-ChildItem -LiteralPath $staging -Recurse -File | ForEach-Object { Rel $_.FullName $staging }) + $deleteList
    foreach ($rel in $keep) {
        $cur = Join-Path $root $rel
        if (Test-Path -LiteralPath $cur -PathType Leaf) {
            $dst = Join-Path (Join-Path $backup 'files') $rel
            New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
            Copy-Item -LiteralPath $cur -Destination $dst -Force
        } else { $added.Add($rel.Replace('\', '/')) }
    }
    foreach ($f in '__MANIFEST__', '__INFO__') {
        if (Test-Path -LiteralPath (Join-Path $root $f)) { Copy-Item -LiteralPath (Join-Path $root $f) -Destination (Join-Path $backup 'meta') -Force }
    }
    Set-Content -LiteralPath (Join-Path $backup 'meta\delete.txt') -Value ($added -join "`n") -Encoding UTF8
    Say ("backup of {0} files" -f $keep.Count)
}
$rc = 16
for ($i = 1; $i -le 4; $i++) {
    & robocopy $staging $root /E /MOVE /R:5 /W:1 /NP /NFL /NDL /NJH /NJS | Out-Null
    $rc = $LASTEXITCODE
    Say "robocopy try $i exit $rc"
    if ($rc -lt 8) { break }
    AppProcs | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
}
if ($rc -lt 8) {
    foreach ($rel in $deleteList) { Remove-Item -LiteralPath (Join-Path $root $rel) -Force -ErrorAction SilentlyContinue }
    Copy-Item -LiteralPath (Join-Path $meta '__MANIFEST__') -Destination $root -Force
    Copy-Item -LiteralPath (Join-Path $meta '__INFO__') -Destination $root -Force
    Remove-Item -LiteralPath $upd -Recurse -Force -ErrorAction SilentlyContinue
    if ($rollback) { Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue }
    Say 'update applied'
} else {
    Say 'update failed; the rest is offered again at the next start'
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show("__FAILED_MSG__" + "`n" + $log, 'pyVideoTrans') | Out-Null
}
if (__RESTART__) { Start-Process -FilePath (Join-Path $root 'sp.exe') -WorkingDirectory $root }
'''


def write_apply_script(root, failed_msg: str = 'The update could not replace all files. Close other programs and start the app again to retry. Log:',
                       restart: bool = True) -> Path:
    root = str(Path(root).resolve()).rstrip('\\/')
    msg = failed_msg.replace('"', "'").replace('$', '').replace(chr(96), '')
    text = (APPLY_PS1.replace('__ROOT__', root.replace("'", "''")).replace('__BACKUP__', BACKUP_DIR)
            .replace('__MANIFEST__', MANIFEST_FILE).replace('__INFO__', INFO_FILE).replace('__FAILED_MSG__', msg)
            .replace('__RESTART__', '$true' if restart else '$false'))
    path = Path(root) / UPDATE_DIR / 'apply.ps1'
    path.parent.mkdir(parents=True, exist_ok=True)
    # with a BOM, so Windows PowerShell 5 reads folder names with accents right
    path.write_text(text, encoding='utf-8-sig')
    return path


def launch_apply(root, failed_msg: Optional[str] = None) -> None:
    """Start the script that applies the staged update once the app has exited."""
    import subprocess
    script = write_apply_script(root, failed_msg) if failed_msg else write_apply_script(root)
    flags = 0
    for name in ('DETACHED_PROCESS', 'CREATE_NEW_PROCESS_GROUP', 'CREATE_NO_WINDOW'):
        flags |= getattr(subprocess, name, 0)
    subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
                      '-File', str(script)], cwd=str(Path(root).anchor or root), creationflags=flags,
                     close_fds=True)
