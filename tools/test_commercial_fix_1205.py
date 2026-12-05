"""상업판 결함 수리 시험 (2026-12-05): 운영자 이름 · 잔디 · 가격 미확인.

실행: python tools/test_commercial_fix_1205.py
  - LEAK_RULES(저장소 밖 비공개 규칙 파일)가 있으면 화면에 나가는 글·HTML 에서 회사·사람 이름 검사.
    규칙 파일이 없으면 그 항목만 건너뛴다(이름을 저장소에 적지 않기 위해).
  - 빈 포트로 이 폴더를 띄워 크로미움(412px)으로 연다.
"""
import functools, http.server, json, os, re, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []
NO_PRICE_WORDS = ("가격 미확인",)
# 화면에 '가격 없음'을 이렇게 보여 주면 안 된다
BAD_EMPTY_PRICE = re.compile(r"(?<![0-9,])0원|정보 없음|그린피 미공개|가격미정|문의 필요|가격 정보 없음")


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def leak_patterns():
    path = os.environ.get("LEAK_RULES", "")
    if not (path and os.path.isfile(path)):
        return None
    rules = json.load(open(path, encoding="utf-8"))["rules"]
    # 막음(block) 전부 + '내부 말투'(warn) — 개인 메일은 개인정보처리방침 문의처(privacy.html)에만 있고 이 화면 검사 대상 아님
    return [(r["id"], r["re"]) for r in rules if r["level"] == "block" or r["id"] == "internal_voice"]


def data_tests():
    d = json.load(open(os.path.join(ROOT, "courses_enriched.json"), encoding="utf-8"))
    check("잔디 값 전부 있음(547곳)", all(x.get("g") in ("조선", "양잔디") for x in d),
          str(sum(1 for x in d if x.get("g") not in ("조선", "양잔디"))))
    parts = [p for x in d for p in x.get("parts", [])]
    check("합친 골프장 홀 구성마다 잔디 남음", parts and all(p.get("g") in ("조선", "양잔디") for p in parts),
          f"{sum(1 for p in parts if p.get('g'))}/{len(parts)}")
    conf = [x for x in d if x.get("g_src") == "conflict"]
    check("잔디가 엇갈린 곳은 홀 구성별 잔디가 서로 다름",
          conf and all(len({p.get("g") for p in x["parts"]} - {None}) > 1 for x in conf), str([x["n"] for x in conf]))
    # 가격은 지어내지 않는다: 없는 곳은 0 이 아니라 아예 없음(None)
    check("가격 0원 저장 0곳", not any(x.get(k) == 0 for x in d for k in ("weekday", "weekend", "holiday")))
    src = json.load(open(os.path.join(ROOT, "data", "courses_source_20261204.json"), encoding="utf-8"))
    # 정리본의 가격은 원본의 같은 골프장(주소·전화·이름 중 하나 같음) 행에 같은 금액으로 있어야 한다
    def same_place(x, y):
        return x.get("a") == y.get("a") or (x.get("p") and x.get("p") == y.get("p")) or x["n"].split("(")[0] == y["n"]
    invented = [x["n"] for x in d if x.get("weekday") and not any(
        y.get("weekday") == x["weekday"] and same_place(x, y) for y in src)]
    check("원본에 없는 가격 지어내지 않음", not invented, str(invented[:5]))
    idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    counts = set(re.findall(r"전국 (\d+)개 골프장", idx))
    check("제목·설명의 골프장 수 = 데이터 수", counts == {str(len(d))}, f"{counts} vs {len(d)}")
    man = json.load(open(os.path.join(ROOT, "manifest.json"), encoding="utf-8"))
    check("앱 설명에 개발용 문구(Canvas…) 없음", "Canvas" not in man.get("description", ""))


def served_text_files():
    out = {}
    for f in ("index.html", "app.bundle.js", "manifest.json", "sw.js", "hub-back.js", "v45_privacy.js", "README.md", "AUTO_REPORT.md"):
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            out[f] = open(p, encoding="utf-8", errors="replace").read()
    return out


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def ui_tests(pats):
    from playwright.sync_api import sync_playwright
    port = free_port()
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    shot_dir = os.environ.get("SG_SHOT_DIR")
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            ctx = b.new_context(viewport={"width": 412, "height": 915}, service_workers="block")
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
            pg.wait_for_function("typeof allCourses !== 'undefined' && allCourses.length > 0", timeout=20000)
            pg.wait_for_timeout(1500)
            check("스크립트 오류 0", not errs, "; ".join(errs[:3]))
            body_len = pg.evaluate("document.body.innerText.trim().length")
            cards = pg.evaluate("document.querySelectorAll('.card').length")
            check("빈 화면 아님(목록 카드 보임)", body_len > 500 and cards > 0, f"글자 {body_len} · 카드 {cards}")

            # 1) 운영자 이름: 화면 글 + 실제 HTML + 내려받는 글 파일
            if pats is None:
                print("SKIP 운영자 이름 검사 — LEAK_RULES 없음(저장소 밖 규칙 파일)")
            else:
                hay = {"화면 글": pg.evaluate("document.body.innerText"), "화면 HTML": pg.content(),
                       "제목": pg.title()}
                hay.update(served_text_files())
                hits = [f"{where}:{rid}" for where, txt in hay.items() for rid, rx in pats if re.search(rx, txt)]
                check("화면·내려받는 파일에 운영자 회사·사람 이름 0", not hits, ", ".join(hits[:8]))

            # 2) 잔디: 카드 배지에 '…잔디'
            badges = pg.evaluate("[...document.querySelectorAll('.card .badge-grass')].map(e=>e.innerText.trim())")
            check("카드마다 잔디 배지", badges and len(badges) == cards, f"{len(badges)}/{cards}")
            check("잔디 배지 글이 '조선잔디'·'양잔디'", badges and all(re.match(r"^(조선잔디|양잔디)", t) for t in badges), str(badges[:4]))

            # 3) 가격 미확인 — 카드
            pg.evaluate("""()=>{ document.getElementById('nameSearch').value='고양컨트리클럽'; applyFilters(); renderResults && renderResults(); }""")
            pg.wait_for_timeout(500)
            card_txt = pg.evaluate("(document.querySelector('.card')||{}).innerText||''")
            check("가격 없는 골프장 카드에 '가격 미확인'", "가격 미확인" in card_txt, card_txt.replace("\n", " | ")[:160])
            check("카드에 0원·미공개·빈 가격 문구 없음", not BAD_EMPTY_PRICE.search(card_txt))

            # 상세 — 가격 없는 곳 / 잔디 엇갈린 곳
            for label, js in [("가격 없는 곳", "allCourses.find(c=>!c.weekday&&!c.weekend&&!c.price_conflict)"),
                              ("요금 다시 확인 중인 곳", "allCourses.find(c=>c.price_conflict&&!c.weekday)")]:
                name = pg.evaluate("()=>{const c=%s; showDetail(c); return c.n}" % js)
                pg.wait_for_timeout(400)
                body = pg.evaluate("(document.getElementById('modalBody')||{}).innerText||''")
                if label == "가격 없는 곳":
                    check(f"상세({label} {name})에 '가격 미확인'", "가격 미확인" in body)
                else:
                    check(f"상세({label} {name})에 요금 확인 안내", "다시 확인" in body)
                check(f"상세({label})에 0원·'정보 없음' 없음", not BAD_EMPTY_PRICE.search(body.split("비슷한 골프장")[0]))
                if shot_dir:
                    os.makedirs(shot_dir, exist_ok=True)
                    pg.screenshot(path=os.path.join(shot_dir, f"fix1205_detail_{'noprice' if '없는' in label else 'conflict'}.png"))
                pg.keyboard.press("Escape"); pg.wait_for_timeout(250)

            name = pg.evaluate("()=>{const c=allCourses.find(c=>c.g_src==='conflict'); showDetail(c); return c.n}")
            pg.wait_for_timeout(400)
            body = pg.evaluate("(document.getElementById('modalBody')||{}).innerText||''")
            check(f"상세({name})에 홀 구성별 잔디", "회원제 " in body and "잔디" in body and "양잔디" in body and "조선잔디" in body,
                  [l for l in body.splitlines() if "잔디" in l][:3].__str__())
            pg.keyboard.press("Escape"); pg.wait_for_timeout(250)

            # 비교표: 값 있는 곳 + 없는 곳
            cmp = pg.evaluate("""()=>{ const a=allCourses.find(c=>c.weekday>0), z=allCourses.find(c=>!c.weekday);
                compareList.length=0; compareList.push(a.n, z.n); document.getElementById('compareGo').click();
                return (document.querySelector('.compare-table')||{}).innerText||''; }""")
            pg.wait_for_timeout(300)
            check("비교표에 '가격 미확인'", "가격 미확인" in cmp, cmp.replace("\n", " | ")[:160])
            check("비교표 잔디 칸 '…잔디'", re.search(r"잔디\t(조선잔디|양잔디)", cmp) is not None)

            # 지도 조각이 위에 뜨는 창을 덮지 않게(지도 탭 → 내정보 탭에서 지도가 창 위로 보이던 것)
            iso = pg.evaluate("(()=>{const m=document.getElementById('map');const s=getComputedStyle(m);return s.zIndex+'/'+s.isolation})()")
            check("지도 칸이 자기 층에 갇힘(z 0·isolate)", iso == "0/isolate", iso)

            # 함수 단위
            fp = pg.evaluate("[fmtPrice(0), fmtPrice(null), fmtPriceFull(0), fmtPriceFull(undefined)]")
            check("가격 함수: 없음/0 → '가격 미확인'", all("가격 미확인" in str(v) for v in fp), str(fp))
            check("가격 함수: 있는 값은 그대로", pg.evaluate("fmtPrice(150000)") == "15만" and "150,000원" in pg.evaluate("fmtPriceFull(150000)"))
            b.close()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    data_tests()
    ui_tests(leak_patterns())
    bad = [r for r in results if not r[1]]
    print(f"\n통과 {len(results) - len(bad)}/{len(results)}")
    sys.exit(1 if bad else 0)
