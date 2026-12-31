"""中文 ASR 時間錨點與 Silero VAD 輔助強制對齊模組。"""
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable, Dict, List, Optional, Sequence, Tuple


MIN_VAD_PAUSE_MS = 500
LONG_VAD_PAUSE_MS = 1500
MAX_REFINEMENT_WINDOW_MS = 25000
MIN_CUE_MS = 100
DEFAULT_MS_PER_CHAR = 220.0
MIN_MS_PER_CHAR = 80.0
MAX_MS_PER_CHAR = 450.0

# 常見繁簡與台灣用字異體對照，降低 ASR 輸出字體差異造成的漏匹配
_CHAR_FOLD_MAP: Dict[str, str] = {
    "臺": "台",
    "裏": "裡",
    "為": "為",
    "爲": "為",
    "着": "著",
    "羣": "群",
    "峯": "峰",
    "綫": "線",
    "衞": "衛",
    "佔": "占",
    "採": "采",
    "得": "的",
    "地": "的",
    "她": "他",
    "它": "他",
    "这": "這",
    "个": "個",
    "说": "說",
    "时": "時",
    "会": "會",
    "来": "來",
    "国": "國",
    "学": "學",
    "经": "經",
    "过": "過",
    "对": "對",
    "开": "開",
    "关": "關",
    "问": "問",
    "题": "題",
    "实": "實",
    "际": "際",
    "电": "電",
    "视": "視",
    "闻": "聞",
    "报": "報",
    "导": "導",
    "体": "體",
    "万": "萬",
    "与": "與",
    "为": "為",
    "么": "麼",
    "没": "沒",
    "现": "現",
    "点": "點",
    "种": "種",
    "样": "樣",
    "长": "長",
    "门": "門",
    "间": "間",
    "头": "頭",
    "发": "發",
    "动": "動",
    "进": "進",
    "还": "還",
    "让": "讓",
    "给": "給",
    "从": "從",
    "车": "車",
    "东": "東",
    "两": "兩",
    "书": "書",
    "买": "買",
    "卖": "賣",
    "话": "話",
    "语": "語",
    "请": "請",
    "谢": "謝",
    "认": "認",
    "识": "識",
    "议": "議",
    "论": "論",
    "员": "員",
    "场": "場",
    "处": "處",
    "备": "備",
    "复": "複",
    "够": "夠",
    "湾": "灣",
    "台": "台",
    "新": "新",
    "华": "華",
    "线": "線",
    "网": "網",
    "络": "絡",
    "机": "機",
    "构": "構",
    "业": "業",
    "产": "產",
    "资": "資",
    "讯": "訊",
    "传": "傳",
    "统": "統",
    "计": "計",
    "划": "劃",
    "画": "畫",
    "总": "總",
    "部": "部",
    "长": "長",
    "亲": "親",
    "爱": "愛",
    "见": "見",
    "观": "觀",
    "听": "聽",
    "读": "讀",
    "写": "寫",
    "记": "記",
    "录": "錄",
    "影": "影",
    "响": "響",
    "应": "應",
    "该": "該",
    "当": "當",
    "然": "然",
    "后": "後",
    "里": "裡",
    "面": "面",
    "边": "邊",
    "外": "外",
    "内": "內",
    "只": "只",
    "仅": "僅",
    "并": "並",
    "虽": "雖",
    "但": "但",
    "因": "因",
    "所": "所",
    "以": "以",
    "及": "及",
    "和": "和",
    "跟": "跟",
    "或": "或",
    "者": "者",
    "如": "如",
    "果": "果",
    "若": "若",
    "则": "則",
    "就": "就",
    "才": "才",
    "也": "也",
    "都": "都",
    "很": "很",
    "太": "太",
    "更": "更",
    "最": "最",
    "非": "非",
    "常": "常",
    "真": "真",
    "正": "正",
    "确": "確",
    "错": "錯",
    "误": "誤",
    "难": "難",
    "易": "易",
    "快": "快",
    "慢": "慢",
    "高": "高",
    "低": "低",
    "多": "多",
    "少": "少",
    "大": "大",
    "小": "小",
    "好": "好",
    "坏": "壞",
}


@dataclass(frozen=True)
class AsrWord:
    """ASR 詞級時間戳記。"""
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class AsrSegment:
    """ASR 分段與可選的詞級時間戳記。"""
    start_ms: int
    end_ms: int
    text: str
    words: Tuple[AsrWord, ...] = ()


@dataclass(frozen=True)
class CharAnchor:
    """校訂原文正規化字元與 ASR 真實時間的單調錨點。"""
    edit_idx: int
    asr_idx: int
    time_ms: int


@dataclass(frozen=True)
class CueAlignmentInfo:
    """單條字幕對齊結果與信心診斷資訊。"""
    index: int
    start_ms: int
    end_ms: int
    text: str
    anchored: bool
    low_confidence: bool
    reason: Optional[str] = None


@dataclass
class ZhAlignmentResult:
    """中文 ASR + VAD 對齊完整結果與統計資訊。"""
    aligned_srt: str
    method: str
    cues: List[CueAlignmentInfo] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    matched_anchors: int = 0
    anchored_cues: int = 0
    low_confidence_cues: int = 0
    low_confidence_indices: List[int] = field(default_factory=list)
    vad_speech_regions: int = 0
    fallback_recommended: bool = False


def normalize_zh_text(text: str) -> str:
    """
    正規化中英夾雜字幕文字：轉半形、小寫、去除標點與空白，
    並折疊常見繁簡及異體字以利與 ASR 結果比對。
    """
    out: List[str] = []
    for ch in text:
        code = ord(ch)
        if code == 0x3000:
            continue
        if 0xFF01 <= code <= 0xFF5E:
            ch = chr(code - 0xFEE0)
        if not ch.isalnum():
            continue
        ch = ch.lower()
        ch = _CHAR_FOLD_MAP.get(ch, ch)
        out.append(ch)
    return "".join(out)


def format_srt_time(ms: int) -> str:
    """將毫秒轉換為標準 SRT 時間格式。"""
    clamped = max(0, ms)
    h = clamped // 3_600_000
    rem = clamped % 3_600_000
    m = rem // 60_000
    rem %= 60_000
    s = rem // 1000
    millis = rem % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"


def render_cues_to_srt(cues: Sequence[CueAlignmentInfo]) -> str:
    """將對齊後的字幕列表渲染為標準 SRT 字串。"""
    blocks = [
        f"{cue.index}\n{format_srt_time(cue.start_ms)} --> {format_srt_time(cue.end_ms)}\n{cue.text}"
        for cue in cues
    ]
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def speech_regions_from_pauses(
    pauses: Sequence[Tuple[float, float]],
    min_pause_ms: int = MIN_VAD_PAUSE_MS,
) -> List[Tuple[int, int]]:
    """
    由 Silero VAD 的 pauses 清單推導連續有效人聲區間（毫秒）。
    小於等於 min_pause_ms 的短停頓會合併，大於 min_pause_ms 的長停頓或音樂區間將被排除。
    """
    if len(pauses) < 2:
        return []

    raw_regions: List[Tuple[int, int]] = []
    for idx in range(len(pauses) - 1):
        start_ms = max(0, round(pauses[idx][1] * 1000))
        end_ms = max(0, round(pauses[idx + 1][0] * 1000))
        if end_ms > start_ms:
            raw_regions.append((start_ms, end_ms))

    if not raw_regions:
        return []

    merged: List[Tuple[int, int]] = [raw_regions[0]]
    for start_ms, end_ms in raw_regions[1:]:
        prev_start, prev_end = merged[-1]
        if start_ms - prev_end <= min_pause_ms:
            merged[-1] = (prev_start, max(prev_end, end_ms))
        else:
            merged.append((start_ms, end_ms))
    return merged


def _has_reliable_word_timestamps(seg: AsrSegment) -> bool:
    """
    驗證詞級時間戳記是否具備真實細粒度區分度；
    不假定所有引擎回傳的 words 皆為精準詞級時間。
    """
    if not seg.words:
        return False
    valid_words = [w for w in seg.words if normalize_zh_text(w.text)]
    if len(valid_words) < 2:
        return False
    if normalize_zh_text(seg.text) != "".join(normalize_zh_text(w.text) for w in valid_words):
        return False
    if any(a.start_ms >= b.start_ms for a,b in zip(valid_words, valid_words[1:])):
        return False
    for w in valid_words:
        if w.end_ms <= w.start_ms or w.start_ms < seg.start_ms or w.end_ms > seg.end_ms:
            return False
        if (w.end_ms - w.start_ms) > 10000 and len(normalize_zh_text(w.text)) > 4:
            return False
    return True


def build_asr_timeline(segments: Sequence[AsrSegment]) -> Tuple[str, List[int]]:
    """
    將 ASR segments（僅在通過可靠性檢查時使用 word timestamps）展開為正規化字元序列與對應毫秒時間軸。
    """
    chars: List[str] = []
    times: List[int] = []
    last_time = 0

    for seg in segments:
        if _has_reliable_word_timestamps(seg):
            for word in seg.words:
                norm_w = normalize_zh_text(word.text)
                if not norm_w:
                    continue
                w_start = max(last_time, word.start_ms)
                w_end = max(w_start + 1, word.end_ms)
                span = w_end - w_start
                count = len(norm_w)
                for idx, ch in enumerate(norm_w):
                    t_ms = w_start + round(span * (idx + 0.5) / count)
                    t_ms = max(last_time, t_ms)
                    chars.append(ch)
                    times.append(t_ms)
                    last_time = t_ms
        else:
            norm_s = normalize_zh_text(seg.text)
            if not norm_s:
                continue
            s_start = max(last_time, seg.start_ms)
            s_end = max(s_start + 1, seg.end_ms)
            span = s_end - s_start
            count = len(norm_s)
            for idx, ch in enumerate(norm_s):
                t_ms = s_start + round(span * (idx + 0.5) / count)
                t_ms = max(last_time, t_ms)
                chars.append(ch)
                times.append(t_ms)
                last_time = t_ms

    return "".join(chars), times


def _select_monotonic_blocks(
    blocks: Sequence[Tuple[int, int, int, int]]
) -> List[Tuple[int, int, int, int]]:
    """
    從候選匹配區塊 (e_start, e_end, a_start, a_end) 中選出不重疊且嚴格單調的最大覆蓋子序列。
    """
    if not blocks:
        return []

    ordered = sorted(blocks, key=lambda b: (b[0], b[2], -(b[1] - b[0])))
    # 移除完全被更長區塊涵蓋的候選以維持效率
    n = len(ordered)
    dp = [b[1] - b[0] for b in ordered]
    parent = [-1] * n

    for i in range(n):
        ei_s, ei_e, ai_s, ai_e = ordered[i]
        wi = ei_e - ei_s
        for j in range(i):
            _, ej_e, _, aj_e = ordered[j]
            if ej_e <= ei_s and aj_e <= ai_s:
                cand = dp[j] + wi
                if cand > dp[i]:
                    dp[i] = cand
                    parent[i] = j

    best_idx = max(range(n), key=lambda idx: dp[idx])
    chosen: List[Tuple[int, int, int, int]] = []
    cur = best_idx
    while cur != -1:
        chosen.append(ordered[cur])
        cur = parent[cur]
    chosen.reverse()
    return chosen


def _find_unique_ngram_blocks(
    edit_sub: str,
    asr_sub: str,
    lengths: Sequence[int],
    e_offset: int,
    a_offset: int,
) -> List[Tuple[int, int, int, int]]:
    """
    在指定視窗內尋找同時於校訂稿與 ASR 中皆僅出現一次的 n-gram 並合併為連續區塊。
    """
    diag_runs: Dict[int, List[Tuple[int, int]]] = {}
    for gram_len in lengths:
        if len(edit_sub) < gram_len or len(asr_sub) < gram_len:
            continue
        edit_counts = Counter(edit_sub[i:i + gram_len] for i in range(len(edit_sub) - gram_len + 1))
        asr_counts = Counter(asr_sub[i:i + gram_len] for i in range(len(asr_sub) - gram_len + 1))

        edit_pos: Dict[str, int] = {}
        for i in range(len(edit_sub) - gram_len + 1):
            g = edit_sub[i:i + gram_len]
            if edit_counts[g] == 1 and asr_counts.get(g) == 1:
                edit_pos[g] = i

        if not edit_pos:
            continue

        for j in range(len(asr_sub) - gram_len + 1):
            g = asr_sub[j:j + gram_len]
            if g in edit_pos:
                i = edit_pos[g]
                diag = j - i
                diag_runs.setdefault(diag, []).append((i, i + gram_len))

    merged_blocks: List[Tuple[int, int, int, int]] = []
    for diag, intervals in diag_runs.items():
        intervals.sort()
        cur_s, cur_e = intervals[0]
        for s, e in intervals[1:]:
            if s <= cur_e:
                cur_e = max(cur_e, e)
            else:
                merged_blocks.append((e_offset + cur_s, e_offset + cur_e, a_offset + cur_s + diag, a_offset + cur_e + diag))
                cur_s, cur_e = s, e
        merged_blocks.append((e_offset + cur_s, e_offset + cur_e, a_offset + cur_s + diag, a_offset + cur_e + diag))

    return _select_monotonic_blocks(merged_blocks)


def find_monotonic_anchors(
    edit_norm: str,
    asr_norm: str,
    asr_times_ms: Sequence[int],
) -> List[CharAnchor]:
    """
    三階段單調文字匹配：
    1. 全域唯一片語錨點（避免重複片語跨段落錯配）
    2. 錨點間局部視窗唯一片語（安全匹配重複出現的片語）
    3. 局部 SequenceMatcher 模糊區塊（橋接 ASR 漏字或近音替換）
    """
    if not edit_norm or not asr_norm or not asr_times_ms:
        return []

    short_mode = min(len(edit_norm), len(asr_norm)) < 40
    global_lengths = (10, 8, 6, 5, 4, 3) if short_mode else (10, 8, 6, 5, 4)
    selected = _find_unique_ngram_blocks(edit_norm, asr_norm, global_lengths, 0, 0)

    # 第二階段：在全域錨點切出的局部視窗內匹配重複片語
    def _fill_gaps(
        base_blocks: List[Tuple[int, int, int, int]],
        pass_fn,
    ) -> List[Tuple[int, int, int, int]]:
        boundaries = [(0, 0, 0, 0)] + base_blocks + [(len(edit_norm), len(edit_norm), len(asr_norm), len(asr_norm))]
        added: List[Tuple[int, int, int, int]] = []
        for idx in range(len(boundaries) - 1):
            e_lo = boundaries[idx][1]
            a_lo = boundaries[idx][3]
            e_hi = boundaries[idx + 1][0]
            a_hi = boundaries[idx + 1][2]
            if e_hi - e_lo > 0 and a_hi - a_lo > 0:
                added.extend(pass_fn(e_lo, e_hi, a_lo, a_hi))
        return _select_monotonic_blocks(base_blocks + added)

    def _local_unique_pass(e_lo: int, e_hi: int, a_lo: int, a_hi: int) -> List[Tuple[int, int, int, int]]:
        if e_hi - e_lo < 3 or a_hi - a_lo < 3:
            return []
        local_lens = (6, 5, 4, 3, 2) if max(e_hi - e_lo, a_hi - a_lo) <= 20 else (6, 5, 4, 3)
        return _find_unique_ngram_blocks(edit_norm[e_lo:e_hi], asr_norm[a_lo:a_hi], local_lens, e_lo, a_lo)

    selected = _fill_gaps(selected, _local_unique_pass)

    # 第三階段：針對仍有缺口且長度適中的區間使用 SequenceMatcher 處理漏字/近音
    def _local_fuzzy_pass(e_lo: int, e_hi: int, a_lo: int, a_hi: int) -> List[Tuple[int, int, int, int]]:
        e_len = e_hi - e_lo
        a_len = a_hi - a_lo
        if e_len < 3 or a_len < 3 or max(e_len, a_len) > 400:
            return []
        min_block = 2 if max(e_len, a_len) <= 16 else 3
        matcher = SequenceMatcher(None, edit_norm[e_lo:e_hi], asr_norm[a_lo:a_hi], autojunk=False)
        out: List[Tuple[int, int, int, int]] = []
        for match in matcher.get_matching_blocks():
            if match.size >= min_block:
                out.append((
                    e_lo + match.a,
                    e_lo + match.a + match.size,
                    a_lo + match.b,
                    a_lo + match.b + match.size,
                ))
        return out

    selected = _fill_gaps(selected, _local_fuzzy_pass)

    anchors: List[CharAnchor] = []
    for e_s, e_e, a_s, _ in selected:
        for k in range(e_e - e_s):
            a_idx = a_s + k
            anchors.append(CharAnchor(edit_idx=e_s + k, asr_idx=a_idx, time_ms=asr_times_ms[a_idx]))
    return anchors


class _SpeechTimeline:
    """提供牆上時間（ms）與有效人聲累積時間（ms）之間的雙向映射。"""

    def __init__(self, regions: Sequence[Tuple[int, int]]) -> None:
        self.regions = list(regions)
        self.prefix_speech: List[int] = [0]
        for s_ms, e_ms in self.regions:
            self.prefix_speech.append(self.prefix_speech[-1] + (e_ms - s_ms))
        self.total_speech_ms = self.prefix_speech[-1]

    def wall_to_speech(self, wall_ms: int) -> int:
        if not self.regions:
            return max(0, wall_ms)
        for idx, (r_s, r_e) in enumerate(self.regions):
            if wall_ms <= r_s:
                return self.prefix_speech[idx]
            if wall_ms <= r_e:
                return self.prefix_speech[idx] + (wall_ms - r_s)
        return self.total_speech_ms

    def speech_to_wall(self, speech_ms: float) -> Tuple[int, int]:
        """回傳 (牆上毫秒, 所屬人聲區間索引)。"""
        if not self.regions:
            return max(0, round(speech_ms)), 0
        clamped = max(0.0, min(float(self.total_speech_ms), speech_ms))
        idx = bisect_right(self.prefix_speech, clamped) - 1
        idx = max(0, min(idx, len(self.regions) - 1))
        offset = clamped - self.prefix_speech[idx]
        r_s, r_e = self.regions[idx]
        wall = min(r_e, max(r_s, round(r_s + offset)))
        return wall, idx


def _estimate_ms_per_char(anchors: Sequence[CharAnchor]) -> float:
    """由相鄰錨點估算中位數語速（毫秒/字），作為頭尾未錨定外插依據。"""
    if len(anchors) < 2:
        return DEFAULT_MS_PER_CHAR
    rates: List[float] = []
    for idx in range(len(anchors) - 1):
        de = anchors[idx + 1].edit_idx - anchors[idx].edit_idx
        dt = anchors[idx + 1].time_ms - anchors[idx].time_ms
        if de >= 3 and dt > 0:
            rate = dt / de
            if MIN_MS_PER_CHAR <= rate <= MAX_MS_PER_CHAR:
                rates.append(rate)
    if not rates:
        return DEFAULT_MS_PER_CHAR
    rates.sort()
    return rates[len(rates) // 2]


def _pack_region_cues(
    region_start: int,
    region_end: int,
    proposals: List[Tuple[int, int, int]],
) -> List[Tuple[int, int]]:
    """
    將分配到同一人聲區間的多條字幕安全排入 [region_start, region_end]，
    保證不重疊、正長度且不跨出該人聲區間。
    proposals 每項為 (line_idx, prop_start_ms, prop_end_ms)。
    """
    count = len(proposals)
    if count == 0:
        return []
    avail = max(count, region_end - region_start)
    min_dur = MIN_CUE_MS if avail >= count * MIN_CUE_MS else max(1, avail // count)

    clamped: List[Tuple[int, int]] = []
    for _, p_s, p_e in proposals:
        s = max(region_start, min(region_end - min_dur, p_s))
        e = max(s + min_dur, min(region_end, p_e))
        clamped.append((s, e))

    # 由前向後推開重疊
    for i in range(count):
        s, e = clamped[i]
        if i > 0 and s < clamped[i - 1][1]:
            s = clamped[i - 1][1]
        max_s = region_end - (count - i) * min_dur
        if s > max_s:
            s = max_s
        e = max(s + min_dur, min(region_end - (count - 1 - i) * min_dur, e))
        clamped[i] = (s, e)

    # 由後向前修正邊界確保嚴格單調遞增與正長度
    for i in range(count - 2, -1, -1):
        s, e = clamped[i]
        next_s = clamped[i + 1][0]
        if e > next_s:
            e = next_s
        if e - s < min_dur:
            s = max(region_start + i * min_dur, e - min_dur)
        clamped[i] = (s, e)

    return clamped


def plan_asr_refinement_windows(
    asr_segments: Sequence[AsrSegment],
    pauses: Sequence[Tuple[float, float]],
    long_pause_ms: int = LONG_VAD_PAUSE_MS,
    max_window_ms: int = MAX_REFINEMENT_WINDOW_MS,
) -> Tuple[List[int], List[Tuple[int, int]]]:
    """
    找出跨越 VAD 長人聲停頓（如長音樂過場）或過寬的 ASR segments，
    並僅針對這些區段切出實際人聲短窗（15~25 秒或依長停頓分段）以供重轉錄。
    """
    if not asr_segments or len(pauses) < 2:
        return [], []

    all_pauses_ms = [
        (max(0, round(a * 1000)), max(0, round(b * 1000)))
        for a, b in pauses
        if round((b - a) * 1000) > MIN_VAD_PAUSE_MS
    ]
    long_pauses_ms = [
        (p_s, p_e)
        for p_s, p_e in all_pauses_ms
        if (p_e - p_s) >= long_pause_ms
    ]

    problematic_indices: List[int] = []
    for idx, seg in enumerate(asr_segments):
        crosses_long = any(seg.start_ms < p_s + 200 and seg.end_ms > p_e - 200 for p_s, p_e in long_pauses_ms)
        wide_crossing = (seg.end_ms - seg.start_ms) > 30000 and any(
            seg.start_ms < p_s + 200 and seg.end_ms > p_e - 200 for p_s, p_e in all_pauses_ms
        )
        if crosses_long or wide_crossing:
            problematic_indices.append(idx)

    if not problematic_indices:
        return [], []

    speech_regions = speech_regions_from_pauses(pauses, min_pause_ms=MIN_VAD_PAUSE_MS)
    if not speech_regions:
        return [], []

    # A subsecond VAD fragment alone lacks enough context for re-decoding.
    selected_regions: List[Tuple[int, int]] = []
    for r_s, r_e in speech_regions:
        if r_e - r_s >= 800 and any(asr_segments[i].start_ms < r_e and asr_segments[i].end_ms > r_s for i in problematic_indices):
            selected_regions.append((r_s, r_e))

    if not selected_regions:
        return [], []

    # 合併間距小於 long_pause_ms 且總長不超過 max_window_ms 的相鄰短人聲區間，減少無謂切窗
    grouped_windows: List[Tuple[int, int]] = [selected_regions[0]]
    for r_s, r_e in selected_regions[1:]:
        prev_s, prev_e = grouped_windows[-1]
        if (r_s - prev_e) < long_pause_ms and (r_e - prev_s) <= max_window_ms:
            grouped_windows[-1] = (prev_s, r_e)
        else:
            grouped_windows.append((r_s, r_e))

    # 若單一人聲區間仍超過 max_window_ms，切分為約 20 秒的短窗
    final_windows: List[Tuple[int, int]] = []
    chunk_target_ms = min(max_window_ms, 20000)
    for w_s, w_e in grouped_windows:
        if (w_e - w_s) <= max_window_ms:
            final_windows.append((w_s, w_e))
            continue
        cursor = w_s
        while cursor < w_e:
            next_end = min(w_e, cursor + chunk_target_ms)
            if w_e - next_end < 5000:
                next_end = w_e
            final_windows.append((cursor, next_end))
            cursor = next_end

    return problematic_indices, final_windows


def refine_asr_segments_with_windows(
    asr_segments: Sequence[AsrSegment],
    pauses: Sequence[Tuple[float, float]],
    window_transcribe_fn: Callable[[Sequence[Tuple[int, int]]], Tuple[List[Optional[List[AsrSegment]]], List[str]]],
) -> Tuple[List[AsrSegment], List[str], List[Tuple[int, int]], Dict[str, int]]:
    """
    針對跨越長停頓的寬 ASR segments 執行短窗重轉錄，並以精確時間錨點替換原寬段。
    若重轉錄失敗或回傳為空，保留原始 segment 並回傳 unrefined_ranges 供低信心標註。
    """
    problematic_indices, windows_ms = plan_asr_refinement_windows(asr_segments, pauses)
    if not problematic_indices:
        return (
            list(asr_segments),
            [],
            [],
            {"refined_windows": 0, "refined_segments": 0, "failed_windows": 0},
        )


    window_results, warnings = window_transcribe_fn(windows_ms) if windows_ms else ([], [])

    failed_ranges = [w for i,w in enumerate(windows_ms)
                     if i >= len(window_results) or not window_results[i]]
    # Replace complete windows atomically. Never mix duplicated ASR text from
    # neighboring segments or partially successful retries of the same segment.
    blocked = list(failed_ranges)
    good = [w for w, result in zip(windows_ms, window_results) if result]
    while True:
        unsafe = [s for s in asr_segments if any(s.start_ms < b and s.end_ms > a for a,b in blocked)]
        usable = [(a,b) for a,b in good if not any(s.start_ms < b and s.end_ms > a for s in unsafe)]
        if len(usable) == len(good):
            break
        blocked.extend(w for w in good if w not in usable)
        good = usable
    refined_pool = [s for w, group in zip(windows_ms, window_results) if w in good for s in group or []]
    kept_originals = [s for s in asr_segments if not any(
        a <= (s.start_ms + s.end_ms) / 2 < b for a,b in good)]
    for i in problematic_indices:
        seg = asr_segments[i]
        if seg in kept_originals and any(seg.start_ms < b and seg.end_ms > a for a,b in good):
            kept_originals.remove(seg)
    unrefined_ranges = blocked + [(s.start_ms,s.end_ms) for s in unsafe]
    unrefined_ranges.extend((s.start_ms,s.end_ms) for i,s in enumerate(asr_segments)
                             if i in problematic_indices and s in kept_originals)
    refined_window_count = len(good)
    merged = sorted(kept_originals + refined_pool, key=lambda s: (s.start_ms, s.end_ms))
    stats = {
        "refined_windows": refined_window_count,
        "refined_segments": len(refined_pool),
        "failed_windows": len(failed_ranges),
    }
    return merged, warnings, unrefined_ranges, stats


def align_zh_with_asr(
    lines: Sequence[str],
    asr_segments: Sequence[AsrSegment],
    pauses: Sequence[Tuple[float, float]],
    unrefined_ranges: Sequence[Tuple[int, int]] = (),
) -> ZhAlignmentResult:
    """
    使用 ASR 時間錨點與 Silero VAD 有效人聲區間對中文校訂稿進行強制對齊。
    若無有效 ASR 錨點則標記 fallback_recommended=True，交由呼叫端退回 Aeneas + VAD。
    """
    clean_lines = [line.strip() for line in lines if line.strip()]
    if not clean_lines:
        return ZhAlignmentResult(aligned_srt="", method="asr_anchored_vad", fallback_recommended=True)

    edit_parts: List[str] = []
    line_spans: List[Tuple[int, int]] = []
    cursor = 0
    for line in clean_lines:
        norm = normalize_zh_text(line)
        edit_parts.append(norm)
        line_spans.append((cursor, cursor + len(norm)))
        cursor += len(norm)
    edit_norm = "".join(edit_parts)

    asr_norm, asr_times_ms = build_asr_timeline(asr_segments)
    anchors = find_monotonic_anchors(edit_norm, asr_norm, asr_times_ms)

    min_chars = 2 if len(edit_norm) < 30 else 4
    if not edit_norm or len(anchors) < min_chars or (len(edit_norm) >= 30 and len(anchors) / len(edit_norm) < 0.08):
        return ZhAlignmentResult(
            aligned_srt="",
            method="asr_anchored_vad",
            matched_anchors=len(anchors),
            fallback_recommended=True,
            warnings=["ASR 與校訂稿文字匹配度過低，將退回 Aeneas + Silero VAD 對齊，建議人工校對時間碼。"],
        )

    speech_regions = speech_regions_from_pauses(pauses)
    if not speech_regions:
        # 理論上 detect_pauses 會先擋掉無聲，此為防禦性保護
        max_t = max(asr_times_ms[-1], 1000)
        speech_regions = [(0, max_t)]

    timeline = _SpeechTimeline(speech_regions)
    anchor_speech = [(a.edit_idx, float(timeline.wall_to_speech(a.time_ms))) for a in anchors]
    anchor_edit_indices = [a[0] for a in anchor_speech]
    ms_per_char = _estimate_ms_per_char(anchors)

    def _edit_idx_to_speech(e_idx: int) -> float:
        pos = bisect_right(anchor_edit_indices, e_idx)
        if pos == 0:
            first_e, first_s = anchor_speech[0]
            return max(0.0, first_s - (first_e - e_idx) * ms_per_char)
        if pos >= len(anchor_speech):
            last_e, last_s = anchor_speech[-1]
            return min(float(timeline.total_speech_ms), last_s + (e_idx - last_e) * ms_per_char)
        e0, s0 = anchor_speech[pos - 1]
        e1, s1 = anchor_speech[pos]
        if e1 == e0:
            return s0
        return s0 + (s1 - s0) * (e_idx - e0) / (e1 - e0)

    # 先計算每條字幕在累積人聲座標的區間，再分配到單一 VAD 人聲區間
    region_buckets: Dict[int, List[Tuple[int, int, int]]] = {}
    last_region_idx = 0
    line_anchored: List[bool] = []
    line_anchor_dist: List[int] = []

    for i, (e_s, e_e) in enumerate(line_spans):
        if e_e == e_s:
            # 純標點符號行給最小長度並緊接前一句
            s_sp = _edit_idx_to_speech(e_s)
            e_sp = min(float(timeline.total_speech_ms), s_sp + MIN_CUE_MS)
        else:
            s_sp = _edit_idx_to_speech(e_s)
            e_sp = _edit_idx_to_speech(e_e)
            if e_sp <= s_sp:
                e_sp = min(float(timeline.total_speech_ms), s_sp + MIN_CUE_MS)

        mid_sp = 0.5 * (s_sp + e_sp)
        _, reg_idx = timeline.speech_to_wall(mid_sp)
        reg_idx = max(last_region_idx, reg_idx)
        last_region_idx = reg_idx

        prop_s, _ = timeline.speech_to_wall(s_sp)
        prop_e, _ = timeline.speech_to_wall(e_sp)
        region_buckets.setdefault(reg_idx, []).append((i, prop_s, prop_e))

        # 檢查該句是否直接命中錨點與距離最近錨點字元數
        pos = bisect_right(anchor_edit_indices, e_s)
        has_anchor = any(e_s - 1 <= ae <= e_e for ae in anchor_edit_indices[max(0, pos - 2):pos + 3])
        nearest = min(
            (abs(ae - e_s) for ae in anchor_edit_indices[max(0, pos - 1):pos + 2]),
            default=9999,
        )
        line_anchored.append(has_anchor)
        line_anchor_dist.append(nearest)

    final_times: List[Tuple[int, int]] = [(0, MIN_CUE_MS)] * len(clean_lines)
    for reg_idx, proposals in region_buckets.items():
        r_s, r_e = speech_regions[reg_idx]
        packed = _pack_region_cues(r_s, r_e, proposals)
        for (line_idx, _, _), (fs, fe) in zip(proposals, packed):
            final_times[line_idx] = (fs, fe)

    cues: List[CueAlignmentInfo] = []
    low_indices: List[int] = []
    anchored_count = 0
    for i, text in enumerate(clean_lines):
        fs, fe = final_times[i]
        is_anchored = line_anchored[i]
        if is_anchored:
            anchored_count += 1
        char_len = max(1, line_spans[i][1] - line_spans[i][0])
        squeezed = (fe - fs) < max(MIN_CUE_MS, min(400, char_len * 35))
        far_unanchored = (not is_anchored) and line_anchor_dist[i] > 15
        in_unrefined = any(fs < u_e and fe > u_s for u_s, u_e in unrefined_ranges)
        low_conf = far_unanchored or squeezed or in_unrefined
        reason = None
        if in_unrefined:
            reason = "跨越長停頓之 ASR 區段重轉錄失敗，時間碼可能偏移"
        elif far_unanchored:
            reason = "未命中 ASR 錨點且距離相鄰錨點較遠"
        elif squeezed:
            reason = "有效人聲區間較窄，時間長度經壓縮"
        if low_conf:
            low_indices.append(i + 1)
        cues.append(
            CueAlignmentInfo(
                index=i + 1,
                start_ms=fs,
                end_ms=fe,
                text=text,
                anchored=is_anchored,
                low_confidence=low_conf,
                reason=reason,
            )
        )

    warnings: List[str] = []
    anchored_ratio = anchored_count / len(clean_lines)
    if anchored_ratio < 0.35:
        warnings.append(
            f"ASR 文字錨點覆蓋率較低（{anchored_count}/{len(clean_lines)} 句），未匹配區間已依鄰近錨點與 VAD 人聲區間插值，建議手動覆核。"
        )
    if low_indices:
        warnings.append(
            f"共有 {len(low_indices)} 條字幕標示為低信心（需手動校正時間碼）。"
        )

    srt = render_cues_to_srt(cues)
    return ZhAlignmentResult(
        aligned_srt=srt,
        method="asr_anchored_vad",
        cues=cues,
        warnings=warnings,
        matched_anchors=len(anchors),
        anchored_cues=anchored_count,
        low_confidence_cues=len(low_indices),
        low_confidence_indices=low_indices,
        vad_speech_regions=len(speech_regions),
        fallback_recommended=False,
    )
