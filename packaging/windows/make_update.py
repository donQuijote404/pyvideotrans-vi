"""Write the update files of a build (see videotrans/util/updater.py).

  dist/update_info.json        build tag, variant, version, commit
  dist/update_manifest.json    sha256 and size of every app file
  <out>/pyvideotrans-<variant>-manifest.json
  <out>/pyvideotrans-<variant>-patch.zip/.json   files changed since the last build of the variant

Usage: python make_update.py --dist DIR --variant gpu --tag build-12 --version v4.19-vi --repo OWNER/NAME --out release
"""
import argparse
import importlib.util
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# load the module on its own: importing the videotrans package would pull in the whole app
_spec = importlib.util.spec_from_file_location('updater', ROOT / 'videotrans' / 'util' / 'updater.py')
up = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(up)


INSTALL_HELP = """Bản tiếng Việt cho Windows 10/11.
- gpu: máy có card NVIDIA (driver hỗ trợ CUDA 12.8)
- cpu: mọi máy, nhẹ hơn

Cài lần đầu: tải tất cả các phần .7z.00x của một bản về cùng thư mục, dùng 7-Zip giải nén tệp .7z.001, rồi chạy sp.exe.
Đã cài từ build-12 trở đi: dùng Trợ giúp > Kiểm tra cập nhật trong app, chỉ tải phần thay đổi (tệp pyvideotrans-*-patch.zip)."""


def whats_new(changelog: Path = ROOT / 'CHANGELOG_VI.md') -> str:
    """The newest section of CHANGELOG_VI.md, without its heading."""
    try:
        text = changelog.read_text(encoding='utf-8')
    except OSError:
        return ''
    parts = text.split('\n## ')
    if len(parts) < 2:
        return ''
    return parts[1].split('\n', 1)[1].strip() if '\n' in parts[1] else ''


def release_body() -> str:
    # the app shows the part before the "---" line (updater.release_notes)
    new = whats_new()
    return (f'{new}\n\n---\n' if new else '\n---\n') + INSTALL_HELP + '\n'


def main() -> int:
    ap = argparse.ArgumentParser()
    for a in ('--dist', '--variant', '--tag', '--version', '--repo', '--out'):
        ap.add_argument(a, required=True)
    ap.add_argument('--notes', help='write the release text here (what is new + install help)')
    args = ap.parse_args()
    if args.notes:
        Path(args.notes).parent.mkdir(parents=True, exist_ok=True)
        Path(args.notes).write_text(release_body(), encoding='utf-8')
    dist, out = Path(args.dist), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    info = {'tag': args.tag, 'variant': args.variant, 'version': args.version, 'repo': args.repo,
            'commit': os.environ.get('GITHUB_SHA', ''),
            'built': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    (dist / up.INFO_FILE).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    files = up.build_manifest(dist)
    manifest = {'tag': args.tag, 'files': files}
    (dist / up.MANIFEST_FILE).write_text(json.dumps(manifest), encoding='utf-8')
    shutil.copy2(dist / up.MANIFEST_FILE, out / up.asset_name(args.variant, 'manifest.json'))
    total = sum(s for _, s in files.values())
    print(f'manifest: {len(files)} files, {total / 2**30:.2f} GB')

    gh = up.GitHub(args.repo, os.environ.get('GITHUB_TOKEN', ''))
    name = up.asset_name(args.variant, 'manifest.json')
    try:
        prev = next((r for r in gh.releases() if r['tag_name'] != args.tag and up._asset(r, name)), None)
    except Exception as e:  # no patch is not fatal: the app then asks for the full download
        print(f'cannot list releases: {e}')
        prev = None
    if not prev:
        print('no earlier build with a manifest: no patch')
        return 0
    old = gh.json(up._asset(prev, name))['files']
    fetch, delete = up.changed_files(old, files)
    print(f"since {prev['tag_name']}: {len(fetch)} changed or new files "
          f"({sum(files[p][1] for p in fetch) / 2**20:.1f} MB), {len(delete)} removed")
    for p in fetch[:40]:
        print('  ', p)
    size = up.make_patch(dist, files, old, out / up.asset_name(args.variant, 'patch.zip'),
                         out / up.asset_name(args.variant, 'patch.json'))
    print('patch: too big, full download needed' if size is None else f'patch: {size / 2**20:.1f} MB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
