"""Trim silence touching Mandarin subtitle boundaries before SRT rendering."""
from bisect import bisect_left

from aeneas.exacttiming import TimeValue


MIN_PAUSE = 0.5
START_TOLERANCE_MS = 250  # VAD may still be tracking the previous voice.
END_TOLERANCE_MS = 80  # two Aeneas analysis frames


def trim_edges(fragments, pauses):
    """Only shorten cues. Leave internal pauses and fully silent cues intact."""
    pauses = [(a, b) for a, b in pauses if round((b - a) * 1000) > MIN_PAUSE * 1000]
    ends = [b for _, b in pauses]
    for fragment in fragments:
        begin, end = float(fragment.begin), float(fragment.end)
        first = bisect_left(ends, begin)
        if first < len(pauses):
            left, right = pauses[first]
            if round((left - begin) * 1000) <= START_TOLERANCE_MS:
                begin = right
        last = bisect_left(ends, end - END_TOLERANCE_MS / 1000)
        if last < len(pauses):
            end = min(end, pauses[last][0])
        if end - begin >= 0.1 and (begin, end) != (float(fragment.begin), float(fragment.end)):
            fragment.begin = TimeValue(f"{begin:.3f}")
            fragment.end = TimeValue(f"{end:.3f}")
