"""Assemble the public edition from code and browser dependencies only."""
import shutil
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def asset(archive, member, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as package, package.extractfile('package/' + member) as source:
        destination.write_bytes(source.read())


def build(destination, packages):
    destination.mkdir(parents=True, exist_ok=True)
    vendor = destination / 'vendor'
    for name in ('app.js', 'style.css'):
        shutil.copyfile(ROOT / 'web' / name, destination / name)
    html = (ROOT / 'web/index.html').read_text()
    html = html.replace('<script defer src="/app.js"></script>',
                        '<script src="/vendor/jspdf.js"></script>\n<script type="module" src="/browser.mjs"></script>')
    html = html.replace('Up to 32 MB per PDF. Scans may take a few minutes.',
                        'PDFs you add stay in this browser. Up to 32 MB per file.')
    html = html.replace('Build a practice set from your textbooks and question banks.',
                        'Add your own PDFs in the Source Library, then build a practice set or print an A4 exam.')
    (destination / 'index.html').write_text(html)
    shutil.copyfile(ROOT / 'public/browser.mjs', destination / 'browser.mjs')
    dependencies = {
        'pdfjs-dist-4.10.38.tgz': {
            'build/pdf.min.mjs': 'pdf.mjs', 'build/pdf.worker.min.mjs': 'pdf.worker.mjs',
            'LICENSE': 'pdfjs-LICENSE',
        },
        'jspdf-3.0.4.tgz': {'dist/jspdf.umd.min.js': 'jspdf.js', 'LICENSE': 'jspdf-LICENSE'},
        'tesseract.js-6.0.1.tgz': {
            'dist/tesseract.esm.min.js': 'tesseract.mjs', 'dist/worker.min.js': 'worker.min.js',
            'dist/worker.min.js.LICENSE.txt': 'worker.min.js.LICENSE.txt', 'LICENSE.md': 'tesseract-LICENSE',
        },
        'tesseract.js-core-6.0.0.tgz': {'LICENSE': 'ocr-core/LICENSE',
            'tesseract-core-lstm.wasm.js': 'ocr-core/tesseract-core-lstm.wasm.js'},
        'tesseract.js-data-eng-1.0.0.tgz': {'4.0.0_best_int/eng.traineddata.gz': 'ocr-data/eng.traineddata.gz'},
    }
    for archive, files in dependencies.items():
        for source, target in files.items():
            asset(packages / archive, source, vendor / target)
    with tarfile.open(packages / 'pdfjs-dist-4.10.38.tgz') as pdfjs:
        fonts = [member.name.removeprefix('package/') for member in pdfjs
                 if member.isfile() and member.name.startswith('package/standard_fonts/')]
    for filename in fonts:
        asset(packages / 'pdfjs-dist-4.10.38.tgz', filename, vendor / filename)
    for filename in ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf'):
        shutil.copyfile(Path('/usr/share/fonts/truetype/dejavu') / filename, vendor / filename)
    shutil.copyfile('/usr/share/doc/fonts-dejavu-core/copyright', vendor / 'dejavu-LICENSE')


if __name__ == '__main__':
    build(Path(sys.argv[1]), Path(sys.argv[2]))
