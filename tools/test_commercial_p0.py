"""상업화 P0 시험 (2026-12-04): 데이터 정리 + 묶음 + 412/1440 화면.

실행: python tools/test_commercial_p0.py   (빈 포트로 이 폴더를 띄워 크로미움으로 연다)
화면 사진: 환경변수 SG_SHOT_DIR (없으면 저장 안 함)
"""
import collections, functools, http.server, json, os, re, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def data_tests():
    d = json.load(open(os.path.join(ROOT, "courses_enriched.json"), encoding="utf-8"))
    check("데이터 골프장 수 547", len(d) == 547, str(len(d)))
    names = collections.Counter(x["n"] for x in d)
    check("이름 중복 0", max(names.values()) == 1, str([n for n, c in names.items() if c > 1][:5]))
    check("dup_of 행 0", not any("dup_of" in x for x in d))
    # ±1 주소·전화 쌍이 같은 이름 안에 남지 않음(합쳐졌으니 0)
    check("합친 행 parts 홀 합 일치", all(x["h"] == sum(p["h"] for p in x["parts"]) for x in d if "parts" in x))
    check("양잔디+조선 합 = 전체", sum(1 for x in d if x["g"] in ("양잔디", "조선")) == len(d))
    check("잔디 출처 표식 전부", all(x.get("g_src") in ("list", "conflict") for x in d))
    check("요금 단위 표식(카트·캐디 있는 곳)", all("fee_unit" in x for x in d if x.get("cart") or x.get("caddie")))
    src = json.load(open(os.path.join(ROOT, "data", "courses_source_20261204.json"), encoding="utf-8"))
    check("원본 585행 보존", len(src) == 585, str(len(src)))
    import clean_courses
    again, _ = clean_courses.clean(src)
    check("정리 다시 돌려도 같은 결과", again == d)
    txt = json.dumps(d, ensure_ascii=False)
    # 회사·거래처 이름은 저장소에 적지 않는다 — 비공개 규칙 파일(LEAK_RULES)이 있을 때만 검사
    rules = os.environ.get("LEAK_RULES", "")
    if rules and os.path.isfile(rules):
        blk = [r["re"] for r in json.load(open(rules, encoding="utf-8"))["rules"] if r["level"] == "block"]
        check("유출 흔적 없음(비공개 규칙)", not any(re.search(p, txt) for p in blk))
    else:
        print("SKIP 유출 검사 — LEAK_RULES 없음(저장소 밖 규칙 파일)")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def ui_tests():
    from playwright.sync_api import sync_playwright
    port = free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    shot_dir = os.environ.get("SG_SHOT_DIR")
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            for w, h in ((412, 915), (1440, 900)):
                ctx = b.new_context(viewport={"width": w, "height": h}, service_workers="block")
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                pg.on("console", lambda m, errs=errs: errs.append(m.text) if m.type == "error" and "unpkg" not in m.text and "Failed to load resource" not in m.text else None)
                pg.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
                pg.wait_for_function("typeof allCourses !== 'undefined' && allCourses.length > 0", timeout=20000)
                pg.wait_for_timeout(1500)
                n = pg.evaluate("allCourses.length")
                check(f"[{w}] 화면에 547곳 읽음", n == 547, str(n))
                check(f"[{w}] 스크립트 오류 0", not errs, "; ".join(errs[:3]))
                over = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                check(f"[{w}] 가로 넘침 없음", over <= 1, f"{over}px")
                bundle = pg.evaluate("[...document.scripts].filter(s=>s.src.includes('app.bundle.js')).length")
                check(f"[{w}] 묶음 1개로 읽음", bundle == 1)
                # 종류 필터: 회원제·대중제 골프장은 '대중제' 로도 찾아져야 함
                found = pg.evaluate("allCourses.filter(c=>(c.types||[c.t]).includes('대중제')).some(c=>c.n==='렉스필드')")
                check(f"[{w}] 합친 골프장이 대중제 필터에 잡힘", found)
                # 상세 창: 렉스필드 열어 홀 구성·요금 단위 문구 확인
                opened = pg.evaluate("""() => { const c = allCourses.find(c=>c.n==='렉스필드');
                    try { showDetail(c); return 'ok'; } catch(e) { return String(e); } }""")
                pg.wait_for_timeout(500)
                body = pg.evaluate("(document.getElementById('modalBody')||{}).innerText||''")
                check(f"[{w}] 상세에 홀 구성 표시", "회원제 18홀 + 대중제 9홀" in body, opened)
                check(f"[{w}] 상세에 잔디 출처 안내", "공식 확인 전" in body)
                small = pg.evaluate("""[...document.querySelectorAll('button, a, [role=button]')].filter(e=>{const r=e.getBoundingClientRect();
                    const st=getComputedStyle(e); return r.width>0&&r.height>0&&st.visibility!=='hidden'&&(r.width<24||r.height<24)}).length""")
                check(f"[{w}] 24px 미만 누름 대상 수(참고)", True, str(small))
                toasts = pg.evaluate("[...document.querySelectorAll('.toast, [class*=toast]')].map(e=>e.innerText).join('|')")
                check(f"[{w}] '로드 완료' 성공 알림 없음", "로드 완료" not in toasts)
                axe = os.environ.get("SG_AXE")
                if axe and os.path.exists(axe):
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
                    pg.add_script_tag(path=axe)
                    res = pg.evaluate("""async () => { const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa']}});
                        return r.violations.map(v => ({id: v.id, impact: v.impact, n: v.nodes.length,
                            nodes: v.nodes.slice(0, 6).map(x => x.target.join(' ') + ' :: ' + x.html.slice(0, 110))})); }""")
                    if os.environ.get("SG_AXE_DETAIL"):
                        for v in res:
                            print("  ", v["id"], v["impact"], v["n"])
                            for t in v["nodes"]:
                                print("      ", t)
                    serious = [v for v in res if v["impact"] in ("serious", "critical")]
                    check(f"[{w}] WCAG AA 심각·치명 위반 0", not serious,
                          ", ".join(f'{v["id"]}×{v["n"]}' for v in serious) or f"경미 {len(res)}종")
                if shot_dir:
                    os.makedirs(shot_dir, exist_ok=True)
                    pg.screenshot(path=os.path.join(shot_dir, f"smartgolf_{w}_detail.png"))
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
                    pg.screenshot(path=os.path.join(shot_dir, f"smartgolf_{w}_list.png"))
                ctx.close()
            b.close()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    data_tests()
    ui_tests()
    bad = [r for r in results if not r[1]]
    print(f"\n통과 {len(results) - len(bad)}/{len(results)}")
    sys.exit(1 if bad else 0)
