"""BM25 稀疏检索（jieba 分词），从 kb_chunks.json 内存构建，无需外部索引。"""
from __future__ import annotations

import math
import re
import threading
from array import array
from collections import Counter

import jieba

jieba.setLogLevel(60)  # 静音建词日志

_STOPWORDS = {"的", "了", "和", "是", "在", "与", "及", "或", "一个", "以下", "以下哪一项", "下列",
              "哪些", "哪一种", "哪项", "对于", "关于", "通过", "进行", "可以", "能够", "主要",
              "是否", "所有", "必须"}

# 中文序数等级归一：第三级/三级/3级 → 3级。必须在做 jieba 分词前的文本层完成——
# jieba 把 "3级" 拆成 "3"+"级"，把 "第三级" 当整 token，三种写法在词法上永不相交。
_CN_LEVEL_RE = re.compile(r"第?([一二三四五六七八九十]+)(?=级)")
_CN_DIGITS = {"一": "1", "二": "2", "两": "2", "三": "3", "四": "4", "五": "5",
              "六": "6", "七": "7", "八": "8", "九": "9", "十": "10"}


def normalize_cn_levels(text: str) -> str:
    def repl(match: re.Match) -> str:
        raw = match.group(1)
        if len(raw) == 1:
            return _CN_DIGITS.get(raw, raw)
        if "十" in raw:  # 十→10、十五→15、三十→30
            left, _, right = raw.partition("十")
            tens = _CN_DIGITS.get(left, "1") if left else "1"
            ones = _CN_DIGITS.get(right, "") if right else "0"
            return tens + ones
        return raw

    return _CN_LEVEL_RE.sub(repl, text)


def tokenize(text: str) -> list[str]:
    words = jieba.lcut(normalize_cn_levels(text.lower()))
    # \W 只丢单个标点；单个数字保留——"赋值为5分"的"5"是有效检索词，之前被当成噪声丢弃
    return [w for w in words if w.strip() and w not in _STOPWORDS and not re.fullmatch(r"\W", w)]


def _word_tokens_to_bigrams(tokens: list[str]) -> list[str]:
    bigrams: list[str] = []
    for w in tokens:
        if len(w) >= 2 and re.fullmatch(r"[\u4e00-\u9fff]{2,}", w):
            bigrams.extend(w[i:i + 2] for i in range(len(w) - 1))
    return bigrams


def tokenize_bigrams(text: str) -> list[str]:
    """汉字二元词通道：错别字打断整词匹配（"威胁请报"）时，相邻 bigram 大部分仍对得上。"""
    return _word_tokens_to_bigrams(tokenize(text))


class _BM25Core:
    """单通道 BM25 打分（词级或 bigram 级共用）。"""

    def __init__(self, docs_tokens: list[list[str]]):
        self.size = len(docs_tokens)
        avgdl = sum(map(len, docs_tokens)) / max(self.size, 1)
        frequencies: Counter = Counter()
        for tokens in docs_tokens:
            frequencies.update(set(tokens))
        # One contiguous slice per term. Each document contributes once per unique term.
        self.postings: dict[str, range] = {}
        self.docs = array("I", [0]) * sum(frequencies.values())
        self.weights = array("d", [0]) * len(self.docs)
        cursor = {}
        idfs = {}
        offset = 0
        for term, df in frequencies.items():
            self.postings[term] = range(offset, offset + df)
            cursor[term] = offset
            offset += df
            idfs[term] = math.log(1 + (self.size - df + 0.5) / (df + 0.5))
        k1, b = 1.5, 0.75
        for i, tokens in enumerate(docs_tokens):
            if not tokens:
                continue
            norm = k1 * (1 - b + b * len(tokens) / avgdl)
            for term, count in Counter(tokens).items():
                pos = cursor[term]
                self.docs[pos] = i
                self.weights[pos] = idfs[term] * count * (k1 + 1) / (count + norm)
                cursor[term] += 1

    def score(self, q_tokens: list[str]) -> list[float]:
        scores = [0.0] * self.size
        # Retain duplicates and addition order, including the mixed bigram channel.
        for term in q_tokens:
            for pos in self.postings.get(term, ()):
                scores[self.docs[pos]] += self.weights[pos]
        return scores


def _preserve_identifiers(query: str, base: list[dict], ranked: list[dict]) -> list[dict]:
    """通用标题词不应挤掉正文前六中精确匹配的字母数字术语。"""
    terms = {word for word in tokenize(query)
             if re.fullmatch(r"[a-z0-9]+", word) and not word.isalpha() and not word.isdigit()}
    if not terms:
        return ranked
    result = ranked.copy()
    for pos, item in enumerate(base[:6]):
        if terms.intersection(tokenize(item["text"])):
            index = next(i for i, row in enumerate(result) if row["id"] == item["id"])
            if index > pos:
                result.insert(pos, result.pop(index))
    return result


class BM25Index:
    """词级 BM25 + 错别字兜底通道。

    常规查询（查询词全部在语料词表中）走纯词级打分，排序零扰动；
    查询含词表外词（错别字的特征信号）时切换混词打分（词+bigram），
    用相邻二元词的部分匹配救回被打断的词法召回（docs/05 §3.7 模拟用户评测）。
    """

    _OOV_BLEND_COVERAGE = 0.99

    def __init__(self, docs_tokens: list[list[str]], metadata: list[dict]):
        self.metadata = metadata
        self._word = _BM25Core(docs_tokens)
        # 降级通道用混词打分（词 + bigram 单一分数）：typo 实测优于双通道 RRF
        self._mixed = _BM25Core([t + _word_tokens_to_bigrams(t) for t in docs_tokens])
        self._vocab = {t for tokens in docs_tokens for t in tokens if len(t) >= 2}
        self._title_lock = threading.Lock()

    @classmethod
    def build(cls, chunks: list[dict]) -> "BM25Index":
        return cls([
            tokenize(c.get("embedding_text", c["text"])) for c in chunks
        ], chunks)

    def search_with_titles(self, query: str, top_k: int) -> list[dict]:
        """Experimental title/content recall; preserve original relevance scores."""
        base = self.search(query, len(self.metadata))
        return self.rank_with_titles(query, top_k, base)

    def rank_with_titles(self, query: str, top_k: int, base: list[dict]) -> list[dict]:
        """Fuse a complete, already ranked body pool with titles."""
        title_index = getattr(self, "_title_index", None)
        if title_index is None:
            lock = getattr(self, "_title_lock", None)
            if lock is None:
                lock = threading.Lock()
                self._title_lock = lock
            with lock:
                title_index = getattr(self, "_title_index", None)
                if title_index is None:
                    title_index = BM25Index(
                        [tokenize(c.get("title", "")) for c in self.metadata], self.metadata)
                    self._title_index = title_index
        pool_size = max(30, top_k)
        titles = self._title_index.search(query, pool_size)
        if not titles:
            return base[:top_k]
        items = {item["id"]: item for item in base}
        scores = {item["id"]: 1 / (60 + rank)
                  for rank, item in enumerate(base[:pool_size], 1)}
        for rank, item in enumerate(titles, 1):
            if item["id"] in items:
                scores[item["id"]] = scores.get(item["id"], 0) + 0.25 / (60 + rank)
        ranked = sorted(scores, key=lambda identifier: -scores[identifier])
        return _preserve_identifiers(query, base, [items[i] for i in ranked])[:top_k]

    def _is_degraded(self, q_tokens: list[str]) -> bool:
        """查询含语料外词（≥2 字）视为词法通道退化——错别字的特征信号。"""
        probe = [t for t in set(q_tokens) if len(t) >= 2]
        if not probe:
            return False
        hit = sum(1 for t in probe if t in self._vocab)
        return hit / len(probe) < self._OOV_BLEND_COVERAGE

    def explain(self, query: str) -> dict:
        """Return additive query features for local inspection. Never added to runtime traces."""
        words = tokenize(query)
        mixed = self._is_degraded(words)
        core = self._mixed if mixed else self._word
        features = [(word, word, "word") for word in words]
        if mixed:
            features.extend((word, pair, "bigram") for word in words
                            for pair in _word_tokens_to_bigrams([word]))
        return {
            "channel": "mixed" if mixed else "word",
            "features": [
                {"owner": word, "term": term, "kind": kind,
                 "postings": [[core.docs[pos], core.weights[pos]]
                              for pos in core.postings.get(term, ())]}
                for word, term, kind in features
            ],
        }

    def search(self, query: str, top_k: int) -> list[dict]:
        q_tokens = tokenize(query)
        word_scores = self._word.score(q_tokens)
        if not self._is_degraded(q_tokens):
            ranked = sorted(range(len(word_scores)), key=lambda i: -word_scores[i])[:top_k]
            return [
                {**self.metadata[i], "score": word_scores[i], "word_score": word_scores[i]}
                for i in ranked if word_scores[i] > 0
            ]
        mixed_scores = self._mixed.score(q_tokens + tokenize_bigrams(query))
        ranked = sorted(range(len(mixed_scores)), key=lambda i: -mixed_scores[i])[:top_k]
        return [
            {**self.metadata[i], "score": mixed_scores[i], "word_score": word_scores[i]}
            for i in ranked if mixed_scores[i] > 0
        ]
