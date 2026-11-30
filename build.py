"""Build from the repository root; model files remain an optional local dependency."""
from pathlib import Path
import shutil
import PyInstaller.__main__

root = Path(__file__).resolve().parent
if __name__ == '__main__':
    PyInstaller.__main__.run([
        '--noconfirm', '--windowed', '--onedir', '--name', 'BankDesk',
        '--distpath', str(root / 'dist'), '--workpath', str(root / 'build'),
        '--specpath', str(root), '--collect-all', 'psycopg_binary',
        '--collect-submodules', 'sqlglot', str(root / 'app.py')])
    for name in ('catalog.json', 'chevron.svg', 'README.md'):
        shutil.copy2(root / name, root / 'dist' / 'BankDesk' / name)
