"""SG-01~05 데이터 정리 (2026-12-04 상업화 P0).

courses_enriched.json 을 읽어 같은 시설의 회원제/대중제 중복 행을 한 골프장으로 합치고,
±1 로 지어낸 듯한 주소·전화 복사본을 버리며, 잔디·요금 표시용 표식을 붙인다.

- 원본은 data/courses_source_20261204.json 으로 보존(되돌리기 = 그 파일을 다시 복사).
- 같은 시설 판정: 이름이 같고 좌표가 3km 이내(좌표 없으면 같은 시·군).
- 합친 행: t = '회원제·대중제' 같은 표시용, types = 원래 구분 목록, parts = [{t,h}], h = 홀 합.
- ±1 쌍: 두 행의 전화(또는 번지)가 끝자리 1 차이면 끝자리 0 이 많은 쪽을 남김(같으면 회원제 쪽).
- g_src: 'list' = 수집 목록 기준(공식 확인 전), 'conflict' = 합친 행들끼리 잔디가 달라 확인 필요.
- fee_unit: 카트·캐디는 팀당 요금이라 1인 그린피보다 클 수 있음 → 화면에 '팀당' 표기.
- fee_check: 1인 그린피가 팀당 카트비/4 보다 작으면(9홀 요금 등 의심) 확인 표식.

실행: python tools/clean_courses.py            (courses_enriched.json 갱신)
      python tools/clean_courses.py --check    (쓰지 않고 숫자만)
"""
import json, math, os, re, sys, collections, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "courses_enriched.json")
SRC = os.path.join(ROOT, "data", "courses_source_20261204.json")
TYPE_ORDER = {"회원제": 0, "대중제": 1, "공공대중제": 2}


def km(a, b):
    if a.get("lat") is None or b.get("lat") is None:
        return None
    r = 6371.0
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lng"] - a["lng"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def same_site(a, b):
    d = km(a, b)
    if d is not None:
        return d <= 3.0
    return a.get("r") == b.get("r") and a.get("c") == b.get("c")


def digits(s):
    return re.sub(r"\D", "", s or "")


def off_by_one(x, y):
    """두 문자열이 마지막 숫자 덩어리만 1 차이인지."""
    if not x or not y or x == y:
        return False
    mx, my = re.match(r"^(.*?)(\d+)(\D*)$", x), re.match(r"^(.*?)(\d+)(\D*)$", y)
    if not mx or not my:
        return False
    # 앞부분 비교는 공백·괄호 차이를 무시
    norm = lambda s: re.sub(r"[\s()\-]", "", s)
    if norm(mx.group(1)) != norm(my.group(1)):
        return False
    return abs(int(mx.group(2)) - int(my.group(2))) == 1


def addr_core(a):
    """주소에서 괄호 뒤 꼬리를 떼고 비교용 앞부분만."""
    return re.split(r"\s*[(,/]", a or "")[0].strip()


def zeros(s):
    d = digits(s)
    return len(d) - len(d.rstrip("0"))


def merge(group):
    group = sorted(group, key=lambda x: TYPE_ORDER.get(x["t"], 9))
    base = dict(group[0])
    notes = []
    # 전화: 빈칸 아닌 것 중 고르고, ±1 쌍이면 0 많은 쪽
    phones = [x["p"] for x in group if digits(x.get("p"))]
    chosen_row = group[0]
    if phones:
        best = None
        for x in group:
            p = x.get("p")
            if not digits(p):
                continue
            if best is None or (off_by_one(digits(best["p"]), digits(p)) and zeros(p) > zeros(best["p"])):
                best = x
        chosen_row = best
        base["p"] = best["p"]
        others = sorted({x["p"] for x in group if digits(x.get("p")) and x["p"] != best["p"]})
        for o in others:
            if off_by_one(digits(o), digits(best["p"])):
                notes.append("phone_pm1")
    # 주소: 고른 전화가 나온 행의 주소, ±1 쌍이면 표식
    base["a"] = chosen_row["a"]
    for x in group:
        if x["a"] != base["a"] and off_by_one(addr_core(x["a"]), addr_core(base["a"])):
            notes.append("addr_pm1")
            break
    # 좌표·거리: 고른 행 → 없으면 아무 행
    for k in ("lat", "lng", "d", "tm", "gs"):
        if base.get(k) is None:
            for x in group:
                if x.get(k) is not None:
                    base[k] = x[k]
                    break
    # 요금·링크: 비어 있으면 다른 행에서
    for k in ("weekday", "weekend", "holiday", "site", "book", "cart", "caddie", "price_conflict", "closed"):
        if base.get(k) in (None, "", 0):
            for x in group:
                if x.get(k) not in (None, "", 0):
                    base[k] = x[k]
                    break
    types = []
    for x in group:
        if x["t"] not in types:
            types.append(x["t"])
    base["types"] = types
    # 잔디는 합치기 전 행마다 따로 적혀 있다 → 홀 구성마다 함께 남긴다(합친 뒤에도 잔디 자료가 빠지지 않게)
    base["parts"] = [{"t": x["t"], "h": x["h"], "g": x["g"]} for x in group]
    base["h"] = sum(x["h"] for x in group)
    base["t"] = "·".join(types)
    turfs = {x["g"] for x in group}
    if len(turfs) > 1:
        base["g_conflict"] = sorted(turfs)
    base["merged"] = len(group)
    base.pop("dup_of", None)
    return base, notes


def clean(rows):
    stats = collections.Counter()
    by_name = collections.defaultdict(list)
    for x in rows:
        by_name[x["n"]].append(x)
    out = []
    seen = set()
    for x in rows:
        if id(x) in seen:
            continue
        same = [y for y in by_name[x["n"]] if id(y) not in seen and same_site(x, y)]
        for y in same:
            seen.add(id(y))
        if len(same) > 1:
            rec, notes = merge(same)
            stats["groups_merged"] += 1
            stats["rows_removed"] += len(same) - 1
            if "phone_pm1" in notes or "addr_pm1" in notes:
                stats["pm1_pairs"] += 1
            out.append(rec)
        else:
            rec = dict(x)
            rec.pop("dup_of", None)
            rec["types"] = [rec["t"]]
            out.append(rec)
    # 이름은 같지만 다른 곳(예: 블랙스톤 제주·증평) → 이름 뒤에 시·군
    names = collections.Counter(r["n"] for r in out)
    for r in out:
        if names[r["n"]] > 1:
            r["n"] = f'{r["n"]}({r["c"]})'
            stats["renamed_same_name_other_site"] += 1
    for r in out:
        r["g_src"] = "conflict" if r.get("g_conflict") else "list"
        if r.get("cart") or r.get("caddie"):
            r["fee_unit"] = {"green": "1인", "cart": "팀당", "caddie": "팀당"}
        wd = r.get("weekday")
        if wd and r.get("cart") and wd < r["cart"] / 4:
            r["fee_check"] = True
            stats["fee_check"] += 1
        if r.get("price_conflict") and not wd:
            stats["price_recollect"] += 1
    stats["before"] = len(rows)
    stats["after"] = len(out)
    stats["phone_after"] = sum(1 for r in out if len(digits(r.get("p"))) >= 7)
    return out, stats


def main():
    check = "--check" in sys.argv
    src = SRC if os.path.exists(SRC) else DATA
    rows = json.load(open(src, encoding="utf-8"))
    out, stats = clean(rows)
    print(json.dumps(stats, ensure_ascii=False))
    if check:
        return
    if not os.path.exists(SRC):
        os.makedirs(os.path.dirname(SRC), exist_ok=True)
        shutil.copyfile(DATA, SRC)
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
