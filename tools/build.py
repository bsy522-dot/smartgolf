"""스마트골프 화면 스크립트 묶기 (2026-12-04 상업화 P0, SG 번들화).

index.html 이 한 줄씩 부르던 지연(defer) 스크립트 24개를 원래 순서대로 이어 붙여
app.bundle.js 하나로 만들고 esbuild 로 줄인다. 원본 파일은 그대로 두고 고칠 때는 원본을 고친 뒤
이 스크립트를 다시 돌린다.

  python tools/build.py           → app.bundle.js 생성 + 크기 출력
  python tools/build.py --check   → 묶음이 원본과 맞는지(다시 만들어 같은지)만 확인

esbuild 위치: 환경변수 SG_ESBUILD, 없으면 PATH 의 esbuild.
"""
import gzip, hashlib, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# index.html 의 defer 순서 그대로 (바꾸면 덮어쓰기 순서가 바뀐다)
FILES = [
    "features.js", "v6_patch.js", "v7_patch.js", "v8_patch.js", "v9_patch.js",
    "v22_patch.js", "v23_patch.js", "v24_patch.js", "v25_patch.js", "v27_patch.js",
    "v29_patch.js", "v31_patch.js", "v32_patch.js", "v33_patch.js", "v34_patch.js",
    "v35_patch.js", "v36_patch.js", "v37_patch.js", "v38_patch.js", "v40_patch.js",
    "v41_patch.js", "v42_patch.js", "sg_round.js", "v44_ui.js",
]
OUT = os.path.join(ROOT, "app.bundle.js")


def esbuild():
    exe = os.environ.get("SG_ESBUILD") or shutil.which("esbuild") or shutil.which("esbuild.cmd")
    if not exe:
        sys.exit("esbuild 가 없습니다. SG_ESBUILD 에 경로를 넣거나 npm i -g esbuild")
    return exe


def build_bytes():
    parts = []
    for f in FILES:
        with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
            # 파일 사이 ';' — 앞 파일이 ')' 로 끝나고 다음이 '(' 로 시작할 때 이어 붙어 호출되는 것 방지
            parts.append(f"/* {f} */\n" + fh.read() + "\n;\n")
    src = "".join(parts)
    with tempfile.TemporaryDirectory() as td:
        inp, out = os.path.join(td, "in.js"), os.path.join(td, "out.js")
        with open(inp, "w", encoding="utf-8") as fh:
            fh.write(src)
        r = subprocess.run([esbuild(), inp, "--minify", "--charset=utf8", "--target=es2017",
                            f"--outfile={out}", "--log-level=error"], capture_output=True, text=True)
        if r.returncode:
            sys.exit("esbuild 실패:\n" + r.stderr)
        with open(out, "rb") as fh:
            return len(src.encode("utf-8")), fh.read()


def main():
    raw, data = build_bytes()
    gz = len(gzip.compress(data, 9))
    if "--check" in sys.argv:
        cur = open(OUT, "rb").read() if os.path.exists(OUT) else b""
        same = hashlib.sha256(cur).digest() == hashlib.sha256(data).digest()
        print(f"bundle_up_to_date={same}")
        sys.exit(0 if same else 1)
    with open(OUT, "wb") as fh:
        fh.write(data)
    print(f"files={len(FILES)} source_bytes={raw} bundle_bytes={len(data)} gzip_bytes={gz}")


if __name__ == "__main__":
    main()
