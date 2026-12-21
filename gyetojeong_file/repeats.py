def play_order(bars):
    """한 번 반복하며 둘째 연주에서는 첫째 괄호를 건너뛴다."""
    order = []
    start = ending = None
    for i, bar in enumerate(bars):
        if bar.get("repeat_start"):
            if start is not None:
                raise ValueError("중첩 도돌이표는 지원하지 않습니다.")
            start = i
        if bar.get("ending") == 1:
            ending = i
        if bar.get("ending") == 2 and (not i or not bars[i-1].get("repeat_end")):
            raise ValueError("2번 괄호 앞의 도돌이표를 확인하세요.")
        order.append(bar["number"])
        if bar.get("repeat_end"):
            left = start if start is not None else 0
            right = ending if ending is not None else i+1
            if right <= left:
                raise ValueError("반복 구간의 시작과 끝을 확인하세요.")
            order.extend(b["number"] for b in bars[left:right])
            start = ending = None
    if start is not None or ending is not None:
        raise ValueError("닫히지 않은 도돌이표 또는 1번 괄호가 있습니다.")
    return order
