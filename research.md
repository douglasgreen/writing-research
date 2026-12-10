Because you want a mix of **descriptions and commands (instructions)** across **modern, varied subjects**, relying purely on standard corpora like Wikipedia or news dumps will skew your word frequencies heavily toward declarative/descriptive prose (third-person, past tense, nouns) and undercount imperative verbs (*click, tighten, measure, check*).

Combining **instructional/procedural corpora** with **broad modern descriptive corpora**—while sticking to open/permissive licenses so your open-source project stays legally clean—gives you the best balance.

---

### 1. Best Sources for Commands (Instructions) + Descriptions

#### **wikiHow Dataset (Koupaee & Wang)**
* **Why it fits:** Arguably the single best dataset for your exact criteria. It contains ~230,000 modern articles spanning DIY, cooking, software, car repair, health, finance, relationships, and hobbies. Each step pairs a **bold imperative command** (*headline*) with a **descriptive explanation** (*text*).
* **How to get it:** Originally published via [mahnazkoupaee/WikiHow-Dataset](https://github.com/mahnazkoupaee/WikiHow-Dataset); the consolidated CSV (`wikihowAll.csv.gz`, ~206 MB) is directly downloadable from Hugging Face at [`HHousen/TransformerSum`](https://huggingface.co/HHousen/TransformerSum) or via Kaggle.
* *Tip:* Avoid LLM-generated "wikihow" datasets (like the `wikihow` split in `HuggingFaceTB/cosmopedia`) if you want authentic human word frequencies.

#### **Stack Exchange Data Dump**
* **Why it fits:** Covers 150+ modern communities well beyond coding (Stack Overflow)—including Home Improvement (DIY), Seasoned Advice (cooking), Gardening, Mechanics, Personal Finance, Academia, and Photography. Questions describe problems/context, while answers contain dense step-by-step instructions.
* **License:** CC BY-SA (content-level attribution; deriving word lists is completely fine).
* **How to get it:** Raw XML dumps are hosted on the [Internet Archive](https://archive.org/details/stackexchange), or you can pull pre-cleaned, HTML-stripped JSON/Parquet versions from Hugging Face such as [`mteb/arena-stackexchange`](https://huggingface.co/datasets/mteb/arena-stackexchange) (top 25 sites) or [`raj2708/stackexchange-all`](https://huggingface.co/datasets/raj2708/stackexchange-all).

#### **Wikimedia Multi-Project Corpora (`Wikibooks`, `Wikivoyage`, `Wikipedia`)**
* **Why it fits:** Wikipedia alone is strictly descriptive, so pair it with **Wikibooks** (how-to manuals, recipes, textbooks, technical guides) and **Wikivoyage** (travel descriptions mixed with "Get in / Do / Stay safe" directives).
* **License:** CC BY-SA 4.0.
* **How to get it:**
  * [`common-pile/wikimedia`](https://huggingface.co/datasets/common-pile/wikimedia) on Hugging Face bundles Wikipedia, Wikibooks, Wikivoyage, Wikinews, and Wikiversity in clean text.
  * [`HuggingFaceFW/finewiki`](https://huggingface.co/datasets/HuggingFaceFW/finewiki) provides a cleanly parsed HTML extraction of English Wikipedia (better handling of lists/tables than older XML dumps).

---

### 2. Best Sources for Broad Modern General English

#### **FineWeb / FineWeb-Edu (`HuggingFaceFW/fineweb` & `fineweb-edu`)**
* **Why it fits:** Deduplicated, heavily cleaned modern English web text (2013–2024) covering virtually every subject. `FineWeb-Edu` filters specifically for high-quality educational/explanatory prose (textbooks, tutorials, articles), which is ideal for a writing checker.
* **License:** **ODC-By 1.0** (very permissive; allows commercial and open-source derivative use with attribution).
* **Size note:** The full dataset is terabytes, so you should **stream** a fixed sample (e.g., 500,000 documents) rather than downloading the whole thing.

#### **OERCommons (`common-pile/oercommons`)**
* **Why it fits:** ~9,300 open-access educational documents (lesson plans, worksheets, syllabi, and open textbooks). Worksheets and lesson plans naturally blend explanations with student instructions/exercises.
* **License:** Public Domain / CC BY / CC BY-SA.

#### **Open American National Corpus (OANC)**
* **Why it fits:** If you want a classic, curated, genre-balanced linguistic corpus (~15 million words from 1990 onward) covering spoken transcripts, fiction, journalism, essays, travel guides, and biomedical/technical articles.
* **License:** Completely unrestricted for any use (including commercial and open-source tools).
* **How to get it:** Direct zip/tgz download from [anc.org](https://www.anc.org/data/oanc/download/). *(Note: It stops in the mid-2000s, so pair it with wikiHow or FineWeb for 2010s–2020s vocabulary).*

---

### 3. A Small "Gold Standard" Corpus to Test Your POS Tagger

Before running your Python POS tagger over tens of millions of words, evaluate it on **GUM (Georgetown University Multilayer Corpus)**:
* **Why it fits:** Although small (~228k tokens), it spans 16+ modern genres—explicitly including **how-to guides (wikiHow)**, textbooks, travel guides, news, essays, podcasts, and Reddit—and is **100% manually gold-annotated** for Universal Dependencies & Penn Treebank POS tags and lemmas.
* **Where to get it:** [`amir-zeldes/gum`](https://github.com/amir-zeldes/gum) or Universal Dependencies (`UD_English-GUM`). *(Note: GUM is CC BY-NC-SA 4.0, so use it locally to benchmark your POS tagger's accuracy rather than bundling it into a pipeline if you want your project to remain free of non-commercial restrictions).*

---

### 4. Practical Tips for Your Python Pipeline

1. **Sample by token count to keep the mix balanced:**
   Wikipedia or FineWeb can easily contain 100x more words than wikiHow or Wikibooks. If you merge them raw, descriptive prose will drown out commands. Aim for an intentional split (e.g., 50 million tokens of descriptive/general text + 25–50 million tokens of instructional text like wikiHow + Stack Exchange + Wikibooks).
2. **Watch out for POS-tagger errors on imperative verbs:**
   Many Python taggers (especially smaller statistical models) misclassify sentence-initial imperative verbs as nouns (`NN`) or proper nouns (`NNP`)—especially verb/noun homographs like *"File the edge"*, *"Bolt the cover"*, or *"Water the plant"*. Using a transformer-based tagger (e.g., spaCy's `en_core_web_trf` or `stanza`) significantly reduces this error rate on instructions.
3. **Track dispersion, not just raw frequency:**
   When building a controlled vocabulary, count **document frequency** (how many distinct documents or subject domains a word appears in) alongside raw frequency. That prevents domain-specific words from a single large sub-corpus (e.g., *browser* or *garlic*) from outranking core general-purpose vocabulary.
4. **Streaming Hugging Face datasets without filling your hard drive:**
   You can pull clean, bounded samples directly in Python with `datasets`:

```python
from datasets import load_dataset
import itertools

# Stream 100k documents from FineWeb-Edu without downloading terabytes
fineweb_sample = load_dataset(
    "HuggingFaceFW/fineweb-edu",
    name="sample-10BT",
    split="train",
    streaming=True,
)

for row in itertools.islice(fineweb_sample, 100_000):
    text = row["text"]
    # Run your POS tagger & accumulate lemma+POS frequencies
```
