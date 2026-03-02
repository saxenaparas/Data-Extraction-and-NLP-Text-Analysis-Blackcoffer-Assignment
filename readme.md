# Data Extraction and NLP Text Analysis — Blackcoffer Assignment

---

## 1. How I Approached the Solution

I broke the problem into two clean stages: **data extraction** and **text analysis**. Here's the thinking behind each.

### Stage 1 — Data Extraction (Web Scraping)

The first thing I did was inspect the Blackcoffer Insights website manually using Chrome DevTools before writing a single line of scraping code. I wanted to understand the actual HTML structure rather than guess at it.

What I found: every article page wraps its main content inside a `<div class="td-ss-main-content">` container. This is the rendered article — title, body, everything — cleanly separated from the site's header, footer, sidebar, and navigation. So I targeted that div directly.

Inside that container, there's a fair amount of noise — social share buttons, related post widgets, author bios, comment sections, ads. I stripped all of those out before calling `.get_text()`, so none of that junk ends up in the analysis. The title is pulled separately from `h1.entry-title` and prepended to the body text.

A few practical things I added on top of the basic scraper:
- **Caching**: each scraped article is saved to `articles/<URL_ID>.txt`. If the script is interrupted midway through 855 URLs, re-running it picks up from where it left off instead of starting over.
- **Retry logic**: the HTTP session automatically retries up to 4 times with exponential backoff on server errors (429, 500, 502 etc.), so temporary network blips don't kill the whole run.
- **0.5s crawl delay** between requests to avoid hammering the server.
- **Fallback chain**: if `td-ss-main-content` isn't found (different page template), it falls back to `td-post-content` → `entry-content` → `<article>` → all `<p>` tags, in that order.

### Stage 2 — Text Analysis (NLP)

I followed the methodology described in `Text Analysis.docx` exactly.

**Stop words & dictionary loading**: I merged all 7 provided StopWords files with NLTK's built-in English stop word list to get maximum coverage. The MasterDictionary positive/negative words were filtered against this combined stop word set before building the lookup sets, as specified.

**Tokenisation**: I used `nltk.word_tokenize()` for words and `nltk.sent_tokenize()` for sentences. For the word list, I filtered to `word.isalpha()` only — this cleanly drops punctuation, numbers, and symbols without any regex overhead.

**Two word lists are maintained separately:**
- `words` — all alphabetic tokens (used for readability metrics, syllables, avg word length)
- `cleaned_words` — `words` minus stop words (used for sentiment scores and the WORD COUNT variable)

This matters because the spec treats them differently — sentiment only cares about meaningful words, while readability metrics like Fog Index should reflect the actual density of the text.

**Syllable counting**: Words of 3 characters or fewer are assigned 1 syllable directly (avoids miscounting short words). For longer words, I strip trailing `-es` and `-ed` endings first (as the spec mentions), then count distinct vowel group runs using `[aeiouy]+`. The `y` inclusion matters — words like "system" and "cycle" need it.

**Fog Index**: uses `percentage_complex_words` as a percentage (0–100 scale), not a fraction. The formula `0.4 * (avg_sentence_length + percentage_complex_words)` only makes sense when both terms are in comparable units.

**Personal Pronouns**: used `re.findall(r'\b(I|we|my|ours|us)\b', text, re.I)` with the `re.I` flag so it catches all capitalisation variants (We, MY, etc.). The word boundary `\b` ensures "us" inside other words isn't matched.

---

## 2. How to Run

### Folder structure required

Place `NLP_Analyzer.py` in the same directory as the assignment folder:

```
20211030 Test Assignment/
    ├── MasterDictionary/
    │   ├── positive-words.txt
    │   └── negative-words.txt
    ├── StopWords/
    │   ├── StopWords_Auditor.txt
    │   ├── StopWords_Currencies.txt
    │   ├── StopWords_DatesandNumbers.txt
    │   ├── StopWords_Generic.txt
    │   ├── StopWords_GenericLong.txt
    │   ├── StopWords_Geographic.txt
    │   └── StopWords_Names.txt
    ├── Input.xlsx
    ├── Articles/             -> Extracted/ Scraped Article Files
    ├── Output.xlsx           -> Output Excel File
    ├── README.md             -> Readme with Instructions Documentation
    └── NLP_Analyzer.py       -> Core Analysis Script (.py)
```

### Install dependencies
 
```bash
pip install requests beautifulsoup4 lxml nltk openpyxl pandas
```

NLTK data is downloaded automatically on first run. If you prefer to download it manually beforehand:

```bash
python -c "import nltk; nltk.download('punkt'); nltk.download('punkt_tab'); nltk.download('stopwords')"
```

### Run the script

```bash
python NLP_Analyzer.py
```

The script will:
1. Load stop words and the sentiment dictionary
2. Read all URLs from `Input.xlsx`
3. Scrape each article (skipping any already cached in `articles/`)
4. Run text analysis on each article
5. Save results to `Output.xlsx` in the same directory as the script

Progress is printed to the terminal for every article, including word count, so you can monitor it in real time.

### Re-scrape from scratch (optional)

If you want to clear the cache and re-fetch all articles:

```bash
python NLP_Analyzer.py --recache
```

### Expected runtime

Roughly ~3 minutes or less for all 82 URLs, depending on network speed. The `articles/` cache means subsequent runs (e.g. if you tweak the analysis logic) are near-instant since no re-scraping is needed.

### Output

`Output.xlsx` — columns match `Output Data Structure.xlsx` exactly:

| Column | Description |
|---|---|
| URL_ID | Original ID from Input.xlsx |
| URL | Original URL |
| POSITIVE SCORE | Count of positive words after stop word removal |
| NEGATIVE SCORE | Count of negative words after stop word removal |
| POLARITY SCORE | Range −1 to +1 |
| SUBJECTIVITY SCORE | Range 0 to +1 |
| AVG SENTENCE LENGTH | Words / sentences |
| PERCENTAGE OF COMPLEX WORDS | % of words with > 2 syllables |
| FOG INDEX | Gunning Fog readability score |
| AVG NUMBER OF WORDS PER SENTENCE | Same as avg sentence length per spec |
| COMPLEX WORD COUNT | Raw count of complex words |
| WORD COUNT | Cleaned word count (stop words removed) |
| SYLLABLE PER WORD | Average syllables per word |
| PERSONAL PRONOUNS | Count of I / we / my / ours / us |
| AVG WORD LENGTH | Average characters per word |

---

## 3. Dependencies

| Package | Version | Purpose |
|---|---|---|
| `requests` | ≥ 2.28 | HTTP requests for scraping |
| `beautifulsoup4` | ≥ 4.12 | HTML parsing |
| `lxml` | ≥ 4.9 | Fast HTML parser backend for BeautifulSoup |
| `nltk` | ≥ 3.8 | Sentence & word tokenisation, stop words |
| `openpyxl` | ≥ 3.1 | Reading/writing `.xlsx` files |
| `pandas` | ≥ 2.0 | Data manipulation and Excel I/O |


**Python version**: 3.8 or above.

**NLTK data packages** (auto-downloaded by the script on first run):
- `punkt` — sentence tokeniser
- `punkt_tab` — updated tokeniser model
- `stopwords` — NLTK English stop word list

---
> #### Developed by **[Paras Saxena](https://saxenaparas.vercel.app/)**
---