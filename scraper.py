"""
===========================================
Blackcoffer Data Extraction & NLP Analysis
===========================================
"""

import os, re, sys, time, string
import requests
import pandas as pd
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import nltk
from nltk.tokenize import sent_tokenize, word_tokenize

# NLTK downloads 
for _pkg in ['punkt', 'punkt_tab', 'stopwords']:
    nltk.download(_pkg, quiet=True)
from nltk.corpus import stopwords as nltk_sw

# PATHS
SCRIPT_DIR    = os.path.dirname(os.path.abspath(__file__))
BASE_DIR      = SCRIPT_DIR
MASTER_DIR    = os.path.join(BASE_DIR, "MasterDictionary")
STOPWORDS_DIR = os.path.join(BASE_DIR, "StopWords")
INPUT_FILE    = os.path.join(BASE_DIR, "Input.xlsx")
ARTICLES_DIR  = os.path.join(SCRIPT_DIR, "articles")
OUTPUT_FILE   = os.path.join(SCRIPT_DIR, "Output.xlsx")

os.makedirs(ARTICLES_DIR, exist_ok=True)

# HTTP SESSION with automatic retries 
def build_session():
    s = requests.Session()
    retry = Retry(total=4, backoff_factor=1.5,
                  status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET"])
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://",  HTTPAdapter(max_retries=retry))
    s.headers.update({
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/122.0.0.0 Safari/537.36"),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    return s

SESSION = build_session()

# HTML noise to strip before text extraction 
NOISE_TAGS = ['script','style','nav','header','footer','aside',
              'figure','figcaption','iframe','noscript']
NOISE_CLASSES = [
    'td-post-sharing','td-post-sharing-top','td-post-sharing-bottom',  # social share
    'td-block-related-posts','td-related-left','td-related-right',     # related posts
    'td-tags','td-post-next-prev','td-author-box',                     # meta blocks
    'td-post-comments','comments','comment-respond',                   # comments
    'td-a-rec','td-g-rec',                                             # ads
    'wp-caption','sharedaddy',
]

def strip_noise(tag):
    """Remove noise tags/classes from a BeautifulSoup element in-place."""
    for t in tag.find_all(NOISE_TAGS):
        t.decompose()
    for cls in NOISE_CLASSES:
        for t in tag.find_all(class_=cls):
            t.decompose()
    return tag


def scrape_article(url: str, url_id: str) -> str:
    """
    Scrape article title + body from a Blackcoffer Insights page.

    Selector hierarchy (inspected via Chrome DevTools on Blackcoffer):
      div.td-ss-main-content          <- outer wrapper confirmed via inspect tools
        h1.entry-title                <- article headline
        div.td-post-content           <- article body (WordPress td theme)

    Saves plain text to articles/<url_id>.txt for caching / resumable runs.
    """
    save_path = os.path.join(ARTICLES_DIR, f"{url_id}.txt")

    # Cache hit: reuse saved file only if it has meaningful content 
    if os.path.exists(save_path):
        with open(save_path, 'r', encoding='utf-8') as f:
            cached = f.read().strip()
        if len(cached.split()) >= 30:      # must have real content
            return cached

    # Fetch page 
    try:
        resp = SESSION.get(url, timeout=25)
        resp.raise_for_status()
    except Exception as exc:
        print(f"\n    [FETCH ERROR] {url_id}: {exc}")
        return ""

    soup = BeautifulSoup(resp.text, 'lxml')

    # Title 
    title = ""
    for sel in ['h1.entry-title', 'h1.tdb-title-text', 'h1']:
        tag = soup.select_one(sel)
        if tag:
            title = tag.get_text(separator=' ', strip=True)
            break

    # Main content: div.td-ss-main-content (confirmed via DevTools) 
    # Using the full container after noise removal.
    # Don't going narrow further to td-post-content as articles have intro also paragraphs, subheadings and conclusion text that is under td-ss-main-content but outside of td-post-content
    container = soup.find('div', class_='td-ss-main-content')

    if container:
        body_text = strip_noise(container).get_text(separator=' ', strip=True)

    else:
        # Fallback chain if main container not found 
        print(f"\n    [WARN] td-ss-main-content not found for {url_id}; using fallback")
        fallback = (
            soup.find('div', class_='td-post-content')
            or soup.find('div', class_='entry-content')
            or soup.find('article')
        )
        if fallback:
            body_text = strip_noise(fallback).get_text(separator=' ', strip=True)
        else:
            # Last part: all <p> tags
            body_text = ' '.join(p.get_text(' ', strip=True) for p in soup.find_all('p'))

    # Combine, clean whitespace 
    full_text = f"{title}\n{body_text}".strip()
    full_text = re.sub(r'[ \t]{2,}', ' ', full_text)
    full_text = re.sub(r'\n{3,}', '\n\n', full_text)

    if len(full_text.split()) < 30:
        print(f"\n    [WARN] Very short scrape ({len(full_text.split())} words) for {url_id}")

    # Cache 
    with open(save_path, 'w', encoding='utf-8') as f:
        f.write(full_text)

    return full_text


# LOAD STOP WORDS 
def load_stop_words() -> set:
    sw = set()
    if not os.path.isdir(STOPWORDS_DIR):
        sys.exit(f"[ERROR] StopWords dir not found: {STOPWORDS_DIR}")
    for fname in os.listdir(STOPWORDS_DIR):
        with open(os.path.join(STOPWORDS_DIR, fname),
                  'r', encoding='latin-1', errors='ignore') as f:
            for line in f:
                word = line.strip().split('|')[0].strip().lower()
                if word:
                    sw.add(word)
    sw.update(w.lower() for w in nltk_sw.words('english'))
    return sw


# LOAD MASTER DICTIONARY 
def load_master_dict(stop_words: set):
    pos, neg = set(), set()
    if not os.path.isdir(MASTER_DIR):
        sys.exit(f"[ERROR] MasterDictionary dir not found: {MASTER_DIR}")
    for fname, target in [("positive-words.txt", pos), ("negative-words.txt", neg)]:
        with open(os.path.join(MASTER_DIR, fname),
                  'r', encoding='latin-1', errors='ignore') as f:
            for line in f:
                w = line.strip().lower()
                if w and not w.startswith(';') and w not in stop_words:
                    target.add(w)
    return pos, neg


# SYLLABLE COUNTER 
VOWELS = set('aeiou')

def count_syllables(word: str) -> int:
    w = word.lower().strip(string.punctuation)
    if not w:
        return 0
    # Handle -es / -ed exceptions (don't count as extra syllable)
    if len(w) > 2 and w.endswith('es'):
        w = w[:-2]
    elif len(w) > 2 and w.endswith('ed'):
        w = w[:-2]
    count, prev_vowel = 0, False
    for ch in w:
        v = ch in VOWELS
        if v and not prev_vowel:
            count += 1
        prev_vowel = v
    return max(count, 1)


# TEXT ANALYSIS
def analyze_text(text: str, stop_words: set, pos_words: set, neg_words: set) -> dict:
    ZERO = dict(zip(
        ['POSITIVE SCORE','NEGATIVE SCORE','POLARITY SCORE','SUBJECTIVITY SCORE',
         'AVG SENTENCE LENGTH','PERCENTAGE OF COMPLEX WORDS','FOG INDEX',
         'AVG NUMBER OF WORDS PER SENTENCE','COMPLEX WORD COUNT','WORD COUNT',
         'SYLLABLE PER WORD','PERSONAL PRONOUNS','AVG WORD LENGTH'],
        [0]*13))

    if not text or not text.strip():
        return ZERO

    # Tokenise 
    sentences     = nltk.sent_tokenize(text)
    words         = [w.lower() for w in nltk.word_tokenize(text) if w.isalpha()]
    cleaned_words = [w for w in words if w not in stop_words]

    # Sentiment 
    positive_score = sum(1 for w in cleaned_words if w in pos_words)
    negative_score = sum(1 for w in cleaned_words if w in neg_words)
    epsilon        = 1e-6
    polarity_score    = (positive_score - negative_score) / (positive_score + negative_score + epsilon)
    subjectivity_score = (positive_score + negative_score) / (len(cleaned_words) + epsilon)

    # Readability 
    word_count_raw  = len(words)
    sentence_count  = len(sentences)
    avg_sentence_length = word_count_raw / sentence_count if sentence_count > 0 else 0

    def count_syllables(word):
        word = word.lower()
        if len(word) <= 3:
            return 1
        word = re.sub(r'(es|ed)$', '', word)
        vowel_runs = len(re.findall(r'[aeiouy]+', word))
        return max(1, vowel_runs)

    syllables_per_word      = [count_syllables(w) for w in words]
    complex_word_count      = sum(1 for c in syllables_per_word if c > 2)
    percentage_complex_words = (complex_word_count / word_count_raw) * 100 if word_count_raw > 0 else 0
    fog_index               = 0.4 * (avg_sentence_length + percentage_complex_words)
    avg_syllable_per_word   = sum(syllables_per_word) / word_count_raw if word_count_raw > 0 else 0

    # Personal pronouns — re.I so I/we/my/ours/us all captured 
    personal_pronouns_count = len(re.findall(r'\b(I|we|my|ours|us)\b', text, re.I))

    # Avg word length 
    avg_word_length = sum(len(w) for w in words) / word_count_raw if word_count_raw > 0 else 0

    return {
        'POSITIVE SCORE':                   positive_score,
        'NEGATIVE SCORE':                   negative_score,
        'POLARITY SCORE':                   polarity_score,
        'SUBJECTIVITY SCORE':               subjectivity_score,
        'AVG SENTENCE LENGTH':              avg_sentence_length,
        'PERCENTAGE OF COMPLEX WORDS':      percentage_complex_words,
        'FOG INDEX':                        fog_index,
        'AVG NUMBER OF WORDS PER SENTENCE': avg_sentence_length,
        'COMPLEX WORD COUNT':               complex_word_count,
        'WORD COUNT':                       len(cleaned_words),
        'SYLLABLE PER WORD':                avg_syllable_per_word,
        'PERSONAL PRONOUNS':                personal_pronouns_count,
        'AVG WORD LENGTH':                  avg_word_length,
    }



def main():
    """Main function to run the entire data extraction and analysis pipeline"""
    print("=" * 65)
    print("|  Blackcoffer NLP Pipeline  |")
    print("=" * 65)

    # Handle --recache flag: Deletes all cached .txt files so articles are re-scraped freshly.
    if '--recache' in sys.argv:
        cached_files = [f for f in os.listdir(ARTICLES_DIR) if f.endswith('.txt')]
        if cached_files:
            print(f"\n[--recache] Deleting {len(cached_files)} cached article files...")
            for fname in cached_files:
                os.remove(os.path.join(ARTICLES_DIR, fname))
            print("  Cache cleared. Articles will be re-scraped.\n")
        else:
            print("\n[--recache] No cached files found.\n")
    else:
        cached_count = len([f for f in os.listdir(ARTICLES_DIR) if f.endswith('.txt')])
        if cached_count > 0:
            print(f"\n  NOTE: {cached_count} cached article(s) found in articles/")
            print("  If word counts seem low, run:  python solution.py --recache")


    print("\n[1/3] Loading dictionaries...")
    stop_words = load_stop_words()
    pos_words, neg_words = load_master_dict(stop_words)
    print(f"  Stop words : {len(stop_words):,}")
    print(f"  Positive   : {len(pos_words):,}")
    print(f"  Negative   : {len(neg_words):,}")

    print("\n[2/3] Reading Input.xlsx...")
    df = pd.read_excel(INPUT_FILE, usecols=['URL_ID', 'URL'])
    df = df.dropna(subset=['URL_ID', 'URL']).reset_index(drop=True)
    total = len(df)
    print(f"  Total URLs : {total:,}")

    print(f"\n[3/3] Scraping & Analysing {total} articles...\n")
    results = []

    for i, row in df.iterrows():
        url_id = str(row['URL_ID']).strip()
        url    = str(row['URL']).strip()

        print(f"  [{i+1:>4}/{total}]  {url_id}", end=' ... ')
        sys.stdout.flush()

        text    = scrape_article(url, url_id)
        metrics = analyze_text(text, stop_words, pos_words, neg_words)

        print(f"words={metrics['WORD COUNT']}" if metrics['WORD COUNT'] else "FAILED")

        rec = {'URL_ID': url_id, 'URL': url}
        rec.update(metrics)
        results.append(rec)

        time.sleep(0.5)   # crawl delay

    # Save output 
    COL_ORDER = [
        'URL_ID','URL',
        'POSITIVE SCORE','NEGATIVE SCORE','POLARITY SCORE','SUBJECTIVITY SCORE',
        'AVG SENTENCE LENGTH','PERCENTAGE OF COMPLEX WORDS','FOG INDEX',
        'AVG NUMBER OF WORDS PER SENTENCE','COMPLEX WORD COUNT',
        'WORD COUNT','SYLLABLE PER WORD','PERSONAL PRONOUNS','AVG WORD LENGTH'
    ]
    df_out = pd.DataFrame(results, columns=COL_ORDER)
    df_out.to_excel(OUTPUT_FILE, index=False)

    success = (df_out['WORD COUNT'] > 0).sum()
    print(f"\n{'='*65}")
    print(f"  Done!  {success}/{total} articles analysed successfully.")
    print(f"  Output  : {OUTPUT_FILE}")
    print(f"  Cache   : {ARTICLES_DIR}/")
    print(f"{'='*65}")


if __name__ == "__main__":
    main()