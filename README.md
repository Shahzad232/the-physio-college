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

For a printed test, select a question count and choose **Build exam paper**. Review the separate multiple-choice and fill-in-the-blank sections, edit their text or options, and uncheck questions you want to leave out. The builder aims for a 70/30 mix when the selected sources have enough of both types. **Prepare student PDF** creates an A4 exam with student details, marks and an optional time limit. Both sections include four options per question. Select **Download PDF** to save the file, or **Open PDF** to view and print it. The answers and source notes are visible in review and omitted from the student PDF.
