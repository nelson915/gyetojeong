"""Opt-in, reviewable reduction of a piano upper staff to a single melody."""
from math import isclose
from statistics import median

from gyetojeong_file.pdf_rhythm import apply_triplets, check_measure, record_graces, timeline


def separated_melody(notes, target, gap):
    """Find a complete, distinct upper register without retiming any notes."""
    if not gap or len(notes) < 3 or target <= 0:
        return None
    # Cut only between pitch levels. Never cherry-pick individual onsets to
    # make a bar fit, or drop an unknown duration within the melody.
    ranked = sorted(notes, key=lambda n: n["y"])
    total = 0
    for i, note in enumerate(ranked[:-1], 1):
        if not note["beats"]:
            return None
        total += note["beats"]
        if not isclose(total, target):
            continue
        if i < 2 or ranked[i]["y"] - note["y"] < .95*gap:
            return None
        high = [n for n in notes if n["y"] <= note["y"]]
        low = ranked[i:]
        # A leading displaced chord head can sit one head-width to the left.
        if high[0]["x"] - notes[0]["x"] > 1.4*gap:
            return None
        if any(n.get("stem") == "up" or n.get("lyric") for n in low):
            return None
        if not any(n.get("stem") == "down" for n in low):
            return None
        # Require independent evidence of overlapping parts. A descending
        # scale with an extra note is not automatically accompaniment.
        opposed = any(n.get("stem") == "up" for n in high)
        chords = sum(bool(n.get("chord")) for n in high)
        if not opposed and chords < 2:
            return None
        if not chords and not any(high[0]["x"] <= n["x"] < high[-1]["x"] for n in low):
            return None
        return high
    return None


def upper_voice(events, target, gap=None):
    """Prefer a complete upper voice over simultaneous accompaniment."""
    notes = [e for e in events if e["kind"] == "note"]
    if not notes:
        return events
    rests = [e for e in events if e["kind"] == "rest"]
    if all(r["beats"] for r in rests):
        melody = separated_melody(notes, target-sum(r["beats"] for r in rests), gap)
        if melody:
            return sorted(melody + rests, key=lambda e: e["x"])
    if notes[0]["beats"] == target and notes[0]["symbol"] == "˙":
        return notes[:1]
    upper = [e for e in notes if e.get("stem") == "up" or e["symbol"] == "˙"]
    other = [e for e in notes if e not in upper]
    if (upper and upper[0] is notes[0] and sum(e["beats"] or 0 for e in upper) == target
            and (not other or median(e["y"] for e in upper) < median(e["y"] for e in other))):
        return upper
    if sum(e["beats"] or 0 for e in notes) == target and all(e["beats"] for e in notes):
        return notes
    return events


def upper_triplets(events, bar, staff, bitmap=False):
    """Retry printed triplets on a distinct up-stem part only."""
    upper = [n for n in events if n["kind"] == "note" and
             (n.get("stem") == "up" or n["symbol"] == "˙")]
    lower = [n for n in events if n not in upper]
    g = staff["gap"]
    if (len(upper) < 3 or not lower or not any(n.get("stem") == "down" for n in lower)
            or any(n.get("lyric") or n["kind"] == "rest" for n in lower)
            or upper[0]["x"]-events[0]["x"] > 1.4*g
            or max(n["y"] for n in upper) >= min(n["y"] for n in lower)):
        return events
    apply_triplets(upper, bar["triplet_labels"], staff["top"], g, bar["meter"],
                   .65*g if bitmap else 0)
    return upper if any(n.get("triplet") for n in upper) else events


def estimate(events, target):
    """Use the remaining time for missing values, then quantize cumulative onsets."""
    missing = [e for e in events if not e["beats"]]
    total = sum(e["beats"] or 0 for e in events)
    if missing:
        remain = (target-total)/len(missing)
        fallback = median([e["beats"] for e in events if e["beats"]] or [1])
        for e in missing:
            e["beats"] = remain if remain >= .125 else fallback
    # Preserve a long unmetered run instead of crushing it into one measure.
    total = sum(e["beats"] for e in events)
    if len(events) > target*8:
        target = max(round(total), (len(events)+7)//8)
    grid = 6 if all(isclose(e["beats"]*target/total*6, round(e["beats"]*target/total*6))
                    for e in events) else 8
    elapsed = used = 0
    for i, event in enumerate(events):
        elapsed += event["beats"]
        end = min(round(target*grid)-(len(events)-1-i),
                  max(used+1, round(elapsed*target*grid/total)))
        event["beats"] = (end-used)/grid
        used = end


def prepare_draft(systems):
    """Preserve the time of each quarter-note meter and flag every changed event."""
    base = systems[0]["meter"]
    if base not in ("2/4", "3/4", "4/4"):
        raise ValueError("피아노 초안은 2/4, 3/4, 4/4로 시작하는 악보를 지원합니다.")
    for system in systems:
        original = timeline(system)
        selected = []
        for bar in system["measures"]:
            meter = bar["meter"]
            if meter not in ("2/4", "3/4", "4/4", "6/4"):
                raise ValueError("피아노 초안은 4분음표 기준 박자만 지원합니다.")
            events = [n for n in original if n["measure"] == bar["number"]]
            if not events:
                raise ValueError(f"{bar['number']}마디에서 음표와 쉼표를 찾지 못했습니다.")
            issues = []
            if meter != base:
                issues.append(f"원본 {meter}박자")
            if bar["review"]:
                issues.append("인쇄된 마디 번호 확인")
            if bar["rhythm"] not in ("ok", "pickup"):
                original_bar = events
                normal = [e for e in events if not e.get("grace")]
                if normal and len(normal) != len(events):
                    events = normal
                voice = upper_voice(events, bar["expected"], system.get("staff", {}).get("gap"))
                if voice is events and bar.get("triplet_labels"):
                    voice = upper_triplets(events, bar, system["staff"], system.get("bitmap"))
                if len(voice) < len(events):
                    issues.append("위 성부 선택")
                events = voice
                if normal and len(normal) < len(original_bar):
                    record_graces(original_bar, events)
                    if not any(n.get("grace_pitches") for n in events):
                        issues.append("꾸밈음 생략")
                if any(not e["beats"] for e in events) or not isclose(
                        sum(e["beats"] for e in events), bar["expected"]):
                    estimate(events, bar["expected"])
                    issues.append("리듬 추정")
                check_measure(bar, events, meter)
            if issues:
                for event in events:
                    event["draft_review"] = " · ".join(issues)+" — 원본과 대조하세요."
            selected.extend(events)
        system["notes"] = [e for e in selected if e["kind"] == "note"]
        system["rests"] = [e for e in selected if e["kind"] == "rest"]
        system["meter"] = base
