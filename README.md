# The Physio College · MCQ Studio

A private study workspace for textbook PDFs, MCQ banks, past papers and syllabuses.

## Run locally

Install Python 3.10 or newer and Tesseract with English language data. Then run:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python server.py
```

Open http://127.0.0.1:3000/ and import PDFs from **Source Library**. The app stores source PDFs and indexes in `local-data/` by default. Set `PHYSIO_DATA` to use a different persistent directory. The server binds to localhost by default and is intended for personal use. Keep authentication at the hosting layer if you enable remote access.

Choose a subject, source, chapter and optional topic in **MCQ Studio**. Book mode makes definition-based questions from extracted text. Existing mode imports complete four-option questions. Mixed mode draws from both. Select a syllabus to use its extracted lines as topic keywords, or enter your own keyword. Quiz questions link to the original PDF page. Imported questions without an explicit or recognized source answer remain ungraded. OCR and document formatting can affect extraction accuracy.
