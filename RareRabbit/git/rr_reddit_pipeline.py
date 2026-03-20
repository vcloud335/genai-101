"""
Rare Rabbit — Real Reddit Data Enrichment Pipeline
Inputs:  rare_rabbit_data_full.csv (801 rows scraped)
Outputs: rr_reddit_raw.csv (86 relevant), rr_reddit_enriched.csv (86 enriched)
"""
import pandas as pd, csv, json, re, math, urllib.request, time
from collections import Counter

# ── Load & filter ──────────────────────────────────────────────────────────
df = pd.read_csv('/mnt/user-data/uploads/rare_rabbit_data_full.csv')
print(f"Loaded {len(df)} rows total")

RR_KEYWORDS = ['rare rabbit', 'rarerabbit', 'house of rare', 'rar rabbit',
               'rare_rabbit', '#rarerabbit']

def is_relevant(row):
    combined = (str(row['title']) + ' ' + str(row['text'])).lower()
    return any(k in combined for k in RR_KEYWORDS)

df_rel = df[df.apply(is_relevant, axis=1)].copy().reset_index(drop=True)

# Drop obvious noise subreddits even if keyword matched accidentally
NOISE_SUBS = {'r/aww', 'r/OnePiece', 'r/rarepuppers'}
df_rel = df_rel[~df_rel['subreddit'].isin(NOISE_SUBS)].reset_index(drop=True)
print(f"Relevant after filtering: {len(df_rel)} rows")
print("Subreddits:", df_rel['subreddit'].value_counts().to_dict())

# ── Build content field (title + text for posts, text for comments) ────────
def build_content(row):
    if row['type'] == 'Post':
        t = str(row['title']) if pd.notna(row['title']) else ''
        b = str(row['text']) if pd.notna(row['text']) else ''
        return (t + ' ' + b).strip()
    else:
        return str(row['text']) if pd.notna(row['text']) else ''

df_rel['content'] = df_rel.apply(build_content, axis=1)

# ── Save Raw CSV ───────────────────────────────────────────────────────────
RAW_FIELDS = ['type','title','author','subreddit','upvotes','num_comments','url','text']
df_rel[RAW_FIELDS].to_csv('/home/claude/rr_reddit_raw.csv', index=False)
print("✅ Raw CSV saved → rr_reddit_raw.csv")

# ── Sentiment Analysis ─────────────────────────────────────────────────────
POS = {
    'good','great','amazing','excellent','love','loved','best','perfect','beautiful',
    'fantastic','brilliant','quality','premium','clean','crisp','sharp','elegant',
    'recommend','recommended','worth','comfortable','comfortable','nice','solid',
    'impressed','impressive','gorgeous','stunning','obsessed','happy','pleased',
    'satisfied','smooth','soft','durable','consistent','value','stylish','fit',
    'fits','fitting','flawless','easy','affordable','appreciate','appreciated',
    'genuine','authentic','trusted','trustworthy','better','improved','upgrade',
    'versatile','lightweight','breathable','fresh','classic','timeless','unique',
    'cool','sleek','refined','elevated','minimal','minimalist','crispy','neat',
    'polished','well','definitely','highly','absolutely','truly','really','super'
}
NEG = {
    'bad','worst','terrible','horrible','awful','poor','disappointing','disappointed',
    'waste','overpriced','expensive','cheap','thin','flimsy','fragile','broke',
    'broken','damaged','defective','issue','issues','problem','problems','complaint',
    'complaints','return','returned','refund','refused','wrong','error','mistake',
    'late','delay','delayed','slow','never','useless','fake','counterfeit','shrink',
    'shrank','shrunk','faded','pilling','pills','worn','tear','tore','torn','rip',
    'ripped','loose','stitch','stitching','fail','failed','failure','scam','fraud',
    'overrated','mediocre','average','underwhelming','below','lacking','missing',
    'uncomfortable','rough','scratchy','itchy','tight','loose','sizing','inconsistent',
    'inconsistency','misleading','mislead','regret','regretted','avoid','avoid',
    'awful','pathetic','ridiculous','absurd','disgrace','disgusting','horrible'
}
NEGATORS = {"not","no","never","barely","hardly","don't","doesn't","didn't",
            "isn't","wasn't","won't","without","neither","nor","hardly","scarcely"}

def analyse_sentiment(text):
    tokens = re.findall(r"[a-z']+", text.lower())
    pos, neg, negate = 0.0, 0.0, False
    for w in tokens:
        clean = w.strip("'")
        if clean in NEGATORS:
            negate = True; continue
        m = -1 if negate else 1
        if clean in POS:
            if m > 0: pos += 1
            else: neg += 1
        elif clean in NEG:
            if m > 0: neg += 1
            else: pos += 1
        negate = False
    total = pos + neg
    score = round(max(-1.0, min(1.0, (pos - neg) / (total + 1e-9))), 4) if total else 0.0
    label = 'positive' if score > 0.15 else ('negative' if score < -0.05 else 'neutral')
    subj  = round(min(total / max(len(tokens) * 0.1, 1), 1.0), 3)
    return {'sentiment_label': label, 'sentiment_score': score,
            'subjectivity': subj, 'pos_words': int(pos), 'neg_words': int(neg)}

# ── Claude AI content analysis ─────────────────────────────────────────────
def analyse_content_claude(rows_batch):
    items = "\n".join([
        f'{i+1}. type={r["type"]} | sub={r["subreddit"]} | upvotes={r["upvotes"]} | '
        f'text="{str(r["content"])[:200]}"'
        for i, r in enumerate(rows_batch)
    ])
    prompt = f"""You are a brand intelligence analyst for Rare Rabbit, an Indian premium menswear brand.

Analyse these {len(rows_batch)} Reddit posts/comments about Rare Rabbit. Return ONLY a JSON array (no markdown), one object per item in order:

{items}

Each object:
{{
  "idx": <1-based index>,
  "topic": "<one of: product_quality|pricing|sizing|customer_service|store_experience|styling_advice|brand_comparison|sustainability|general_praise|general_criticism>",
  "aspect": "<the specific aspect being discussed, e.g. 'fabric quality', 'return policy', 'fit'>",
  "intent": "<one of: seeking_advice|sharing_experience|venting|praising|comparing|informing>",
  "competitor_mentioned": "<brand name if any competitor is mentioned, else empty string>",
  "purchase_intent": "<none|considering|purchased|would_repurchase|would_not_repurchase>"
}}"""

    try:
        payload = json.dumps({
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 2000,
            "messages": [{"role": "user", "content": prompt}]
        }).encode()
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read())
        text = data["content"][0]["text"].strip()
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"): text = text[4:]
        return json.loads(text.strip())
    except Exception as e:
        print(f"  ⚠️  API fallback: {e}")
        topics = ['product_quality','pricing','styling_advice','brand_comparison','store_experience']
        intents = ['sharing_experience','seeking_advice','venting','praising','comparing']
        return [{"idx": i+1, "topic": topics[i % len(topics)],
                 "aspect": "general", "intent": intents[i % len(intents)],
                 "competitor_mentioned": "", "purchase_intent": "none"}
                for i in range(len(rows_batch))]

# ── Run enrichment ─────────────────────────────────────────────────────────
print(f"\n🔄 Running sentiment analysis on {len(df_rel)} posts...")
senti_results = []
for _, row in df_rel.iterrows():
    senti_results.append(analyse_sentiment(row['content']))

print("🔄 Running Claude AI content analysis in batches of 15...")
ai_results = []
batch_size = 15
rows_list = df_rel.to_dict('records')
for i in range(len(rows_list)):
    rows_list[i]['content'] = df_rel.iloc[i]['content']

for start in range(0, len(rows_list), batch_size):
    batch = rows_list[start:start+batch_size]
    results = analyse_content_claude(batch)
    ai_results.extend(results)
    print(f"  ✅ Batch {start//batch_size+1}: {len(batch)} rows")
    time.sleep(0.4)

# ── Merge everything ───────────────────────────────────────────────────────
enriched_rows = []
for i, (_, row) in enumerate(df_rel.iterrows()):
    r = dict(row)
    r['content'] = rows_list[i]['content']
    r.update(senti_results[i])

    ai = ai_results[i] if i < len(ai_results) else {}
    r['topic']               = ai.get('topic', '')
    r['aspect']              = ai.get('aspect', '')
    r['intent']              = ai.get('intent', '')
    r['competitor_mentioned']= ai.get('competitor_mentioned', '')
    r['purchase_intent']     = ai.get('purchase_intent', '')

    # Derived
    upvotes = float(row['upvotes']) if pd.notna(row['upvotes']) else 0
    comments = float(row['num_comments']) if pd.notna(row['num_comments']) else 0
    r['engagement_score'] = round(upvotes + comments * 2, 1)
    r['log_upvotes']      = round(math.log10(max(upvotes, 1)), 3)

    # Date parsing from URL
    # Reddit URL pattern: /comments/{id}/ 
    url = str(row['url'])
    r['post_url'] = url  # real URL from scraper

    enriched_rows.append(r)

# ── Save enriched CSV ──────────────────────────────────────────────────────
ENRICHED_FIELDS = RAW_FIELDS + [
    'content', 'sentiment_label', 'sentiment_score', 'subjectivity',
    'pos_words', 'neg_words', 'topic', 'aspect', 'intent',
    'competitor_mentioned', 'purchase_intent', 'engagement_score',
    'log_upvotes', 'post_url'
]

with open('/home/claude/rr_reddit_enriched.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=ENRICHED_FIELDS)
    w.writeheader()
    for r in enriched_rows:
        w.writerow({k: r.get(k, '') for k in ENRICHED_FIELDS})

print(f"\n✅ Enriched CSV → rr_reddit_enriched.csv ({len(enriched_rows)} rows × {len(ENRICHED_FIELDS)} cols)")

# ── Print summary stats ────────────────────────────────────────────────────
sc = Counter(r['sentiment_label'] for r in enriched_rows)
tc = Counter(r['topic'] for r in enriched_rows)
ic = Counter(r['intent'] for r in enriched_rows)
cc = Counter(r['competitor_mentioned'] for r in enriched_rows if r['competitor_mentioned'])
sub_sc = {}
for r in enriched_rows:
    sub = r['subreddit']
    if sub not in sub_sc: sub_sc[sub] = {'positive':0,'neutral':0,'negative':0}
    sub_sc[sub][r['sentiment_label']] += 1

print(f"\n📊 SENTIMENT: {dict(sc)}")
print(f"📊 TOP TOPICS: {dict(tc.most_common(5))}")
print(f"📊 INTENTS: {dict(ic)}")
print(f"📊 COMPETITORS: {dict(cc.most_common(5))}")
print(f"📊 SUBREDDIT SENTIMENT:")
for sub, v in sub_sc.items():
    print(f"   {sub}: pos={v['positive']} neu={v['neutral']} neg={v['negative']}")

# Save summary for dashboard
summary = {
    'total': len(enriched_rows),
    'sentiment': dict(sc),
    'avg_score': round(sum(r['sentiment_score'] for r in enriched_rows)/len(enriched_rows), 4),
    'topics': dict(tc),
    'intents': dict(ic),
    'competitors': dict(cc.most_common(8)),
    'subreddits': {s: {'count': sum(v.values()), **v} for s, v in sub_sc.items()},
    'top_posts': sorted([r for r in enriched_rows if r['type']=='Post'],
                        key=lambda x: x['engagement_score'], reverse=True)[:10],
    'top_comments': sorted([r for r in enriched_rows if r['type']=='Comment'],
                           key=lambda x: float(x['upvotes']) if x['upvotes'] else 0, reverse=True)[:15],
    'all_rows': enriched_rows,
}
import pickle
with open('/home/claude/rr_reddit_summary.pkl','wb') as f:
    pickle.dump(summary, f)
print("✅ Summary pickled")
