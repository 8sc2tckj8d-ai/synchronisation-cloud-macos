"""Construit une application locale pour la session en cours."""
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
apps = Path.home() / 'Applications'
apps.mkdir(exist_ok=True)
target = apps / 'CloudFolderSync.app'
if target.exists():
    raise SystemExit("Une installation existe déjà. Déplacez-la avant de reconstruire.")
# Assembler sur le volume de destination pour ne publier le paquet
# qu’après la préparation de tous ses composants.
with tempfile.TemporaryDirectory(dir=apps) as tmp:
    app = Path(tmp) / target.name
    contents = app / 'Contents'
    (contents / 'MacOS').mkdir(parents=True)
    (contents / 'Resources').mkdir()
    info = dict(CFBundleName='CloudFolderSync', CFBundleIdentifier='local.cloudfoldersync.app',
                CFBundleExecutable='CloudFolderSync', CFBundlePackageType='APPL',
                CFBundleVersion='1', CFBundleShortVersionString='1.0', LSUIElement=True,
                NSFileProviderDomainUsageDescription="Synchroniser les deux dossiers configurés dans iCloud Drive et Google Drive, avec sauvegarde locale avant remplacement ou suppression.")
    (contents / 'Info.plist').write_bytes(plistlib.dumps(info))
    shutil.copyfile(here / 'sync.py', contents / 'Resources/sync.py')
    subprocess.run(['/usr/bin/clang', '-fobjc-arc', '-framework', 'Cocoa',
                    str(here / 'CloudFolderSync.m'), '-o', str(contents / 'MacOS/CloudFolderSync')], check=True)
    subprocess.run(['/usr/bin/codesign', '--sign', '-', str(app)], check=True)
    subprocess.run(['/usr/bin/codesign', '--verify', '--strict', str(app)], check=True)
    app.rename(target)
