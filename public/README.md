# Public MCQ Studio

The public edition serves the same interface and the eleven starter question indexes. Original starter PDFs stay on the private server. PDFs imported by a visitor are read locally, including English OCR for scans, and kept in that browser's IndexedDB. Paper PDFs are generated in the browser.

To build, place the pinned npm tarballs below in a temporary directory. The build also needs the private app's starter indexes and the DejaVu Sans fonts on the build machine.

```sh
npm pack pdfjs-dist@4.10.38 jspdf@3.0.4 tesseract.js@6.0.1 tesseract.js-core@6.0.0 @tesseract.js-data/eng@1.0.0
python public/build.py /path/to/dist /path/to/npm-tarballs
```

Deploy the resulting static directory at the root of an HTTPS site.
