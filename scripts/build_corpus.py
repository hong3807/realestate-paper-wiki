#!/usr/bin/env python3
# [기능군: corpus] 로컬 PDF 반입 — 독립(상호 import 없음). corpus_fetch(arXiv 전용)의 로컬 대체.
"""build_corpus — 로컬 논문 PDF 폴더를 범용 코퍼스 스키마로 반입 (한국어 논문 함정 실측 반영).

입력:  --pdf-dir 의 *.pdf
출력:  <workspace>/60-data/corpus.json  (범용 스키마: id·title·abstract 필수
        + keywords·source_grade·source_file·pages·ingested_at)
       <workspace>/60-data/src/<id>.txt (실재 대조용 전문 — verify_summaries --source-dir 대상)

국문 함정 대응(실측 기반):
  - 스캔본 자동 감지: pdffonts 폰트 0개 또는 추출 문자 < --min-chars(기본 500)
    → pdftoppm -r 300 -gray + tesseract -l kor+eng OCR 분기. source_grade=ocr_scan 기록.
    (kor 단독은 영문 초록·라틴 수치를 숫자 쓰레기로 부순다 — 시범 3편 실측.)
  - 전처리(함정 3·4): 소수점 줄바꿈 봉합("0.\\n913"→"0.913") · 천단위 콤마 제거(30,000→30000).
    verify_summaries의 needle 정규화와 대칭 — 원문쪽 정규화는 여기서 한다.
  - 초록 추출(함정 7): 제목 앵커 불신 — 페이지 블록 성격 점수제(점 리더 밀도·정형구·
    서술 종결 밀도·길이 대역·주요어 줄). 점 리더는 공백 섞인 형태 포함 `(?:[·.]\\s*){4,}`.
  - id(함정 8): 파일명 stem을 NFC 정규화 + 공백/괄호 → '_' 슬러그. macOS 파일명은 NFD라
    그대로 쓰면 요약의 NFC 한글 stem과 영원히 불일치한다. SOURCE_PDF_LINE(`[^\\s(]+`)이
    공백·여는괄호에서 끊기는 것도 슬러그로 회피. id = src/<id>.txt = 요약 source_pdf stem.
  - fail-closed: 초록 미판별·OCR 불가 PDF가 있으면 corpus.json을 쓰지 않고 실패 목록 출력·
    exit 1. --allow-partial 은 성공분만 반입(실패 목록은 그대로 출력 — 조용한 생략 금지).

병합: 기존 corpus.json과 id 기준 병합 — 기존 id는 스킵(멱등 재실행), --force 로 재반입.

의존: python3 표준 라이브러리 + 외부 CLI(pdftotext·pdffonts·pdftoppm·tesseract — OCR시).
자체 검사: `python3 build_corpus.py --self-test` (외부 CLI 0 — 순수 함수만 fixture 검증).
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

CORPUS_REL = "60-data/corpus.json"
SRC_REL = "60-data/src"
OCR_DPI = "300"

# ── 국문 블록 성격 신호 (함정 7 — 제목 앵커 불신, 시범 3편 실측 재보정) ──
DOT_LEADER = re.compile(r"(?:[·.]\s*){4,}")            # 목차 점 리더(공백 섞임 포함)
_KW_TOKENS = r"주\s*요\s*어|주\s*제\s*어|핵\s*심\s*어|중\s*심\s*어|핵심\s*단어|색인어|키\s*워\s*드|Key\s*-?\s*words?"
KEYWORD_LINE = re.compile(rf"^\s*[<\[(【]?\s*(?:{_KW_TOKENS})\s*[>\])】]?\s*[::+ㆍ·]?\s*(.+)$",
                          re.IGNORECASE | re.M)
KEYWORD_CUT = re.compile(rf"[<\[(【]?\s*(?:{_KW_TOKENS})\s*[>\])】]?\s*[::+ㆍ·]", re.IGNORECASE)
# 헤딩 판별 — 인라인 '요약' 단어는 본문에 흔해 오탐(실측: 본문 p.13 오판). 강한 토큰
# (국문초록·Abstract)은 줄머리 접두 허용, 약한 토큰(초록·요약)은 단독줄만.
STRONG_HEAD = re.compile(r"^\s*[【<\[(『]?\s*(?:국\s*문\s*초\s*록|국\s*문\s*요\s*약|논\s*문\s*개\s*요|Abstract|ABSTRACT)\b")
LONE_HEAD = re.compile(r"^\s*[【<\[(『]?\s*(?:초\s*록|요\s*약|요\s*지|SUMMARY)\s*[】>\])』]?\s*$")
NARRATIVE = re.compile(r"[다임음됨]\.")                  # 국문 서술 종결
ENG_SENT = re.compile(r"[a-z]{2,}[.!?](?:\s|$)")        # 영문 초록(학술지 스캔) 문장 종결
FORMULAIC = re.compile(r"본\s?연구|본\s?논문|이\s?연구|연구의?\s?목적|분석\s?결과|시사점")
BOILER = re.compile(r"저작자표시|이용허락|Creative\s*Commons|Legal\s*Code")   # CCL 동의서(실측 p.1)
CHAPTER_HEAD = re.compile(r"^\s*(?:제\s*\d+\s*장|[ⅠⅰIl1L]{1,2}[.。]?\s*서\s*론)")
PAGENO_LINE = re.compile(r"^\s*[-–—\s]*(?:\d{1,4}|[ivxlIVXL]{1,7})[-–—\s]*$")
ABSTRACT_MIN_SCORE = 4                                  # 판별 임계(미달 = fail-closed)
ABSTRACT_MAX_CHARS = 4500
SHORT_TAIL_CHARS = 350                                  # 이어붙인 페이지가 이보다 짧으면 초록 꼬리
CONTINUE_MAX = 3                                        # 연속 이어붙임 최대 페이지
CANDIDATE_HEAD, CANDIDATE_TAIL = 15, 5                  # 후보 창: 앞 15p + 뒤 5p


def heading_pos(page):
    """초록 헤딩 줄 index | None. 점 리더 줄(목차 항목 '국문초록 ····· v')은 제외."""
    for i, ln in enumerate(page.splitlines()):
        if DOT_LEADER.search(ln):
            continue
        if LONE_HEAD.match(ln) or STRONG_HEAD.match(ln):
            return i
    return None


def chapter_start(page):
    """페이지 첫 3개 비공백 줄이 장 표제(제N장·Ⅰ.서론)로 시작하는가 — 연속 정지 신호.
    본문 중간의 연구흐름도 안 '제1장 서론'(함정 7)은 줄머리가 아니라 안 걸린다."""
    lines = [ln for ln in page.splitlines() if ln.strip()][:3]
    return any(CHAPTER_HEAD.match(ln) for ln in lines)


def slugify(stem):
    """파일명 stem → 코퍼스 id. NFC 정규화(함정 8: macOS NFD) 후 공백·괄호류·콤마를 '_'로.
    SOURCE_PDF_LINE(`[^\\s(]+`)이 끊기는 문자를 남기지 않는다."""
    s = unicodedata.normalize("NFC", stem)
    s = re.sub(r"[\s(),\[\]{}|]+", "_", s).strip("_")
    return s or "unnamed"


def preprocess(text):
    """전처리 — NFC 정규화 + 함정 3(소수점 줄바꿈 봉합)·함정 4(천단위 콤마 제거).
    verify_summaries.extract_claim_numbers의 콤마 정규화와 대칭. \\f(페이지 경계)는 보존."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"(\d)\.[ \t]*\n[ \t]*(\d)", r"\1.\2", text)   # 0.\n913 → 0.913
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)                # 30,000 → 30000
    return text


def page_score(page):
    """페이지 블록의 '초록다움' 점수 — 결정론 신호 합산(함정 7: 제목 글자 자체는 불신,
    성격으로 판별). 반환: (점수, 신호 dict — 판별 근거 출력용)."""
    chars = len(re.sub(r"\s", "", page))
    leaders = len(DOT_LEADER.findall(page))
    narrative = len(NARRATIVE.findall(page)) + len(ENG_SENT.findall(page))
    digits = sum(c.isdigit() for c in page)
    sig = {"chars": chars, "leaders": leaders, "narrative": narrative,
           "mark": heading_pos(page) is not None, "formulaic": bool(FORMULAIC.search(page)),
           "kw": bool(KEYWORD_LINE.search(page)), "boiler": bool(BOILER.search(page)),
           "digit_ratio": digits / chars if chars else 0}
    s = 0
    s += 3 if sig["mark"] else 0
    s += 2 if sig["formulaic"] else 0
    s += 2 if sig["kw"] else 0
    s += 2 if narrative >= 5 else (1 if narrative >= 3 else 0)
    s += 2 if 300 <= chars <= 4000 else (-5 if chars < 150 else 0)
    s -= min(2 * leaders, 10)                     # 목차 페이지 강펀치
    s -= 2 if sig["digit_ratio"] > 0.15 else 0    # 표·회귀결과 페이지
    s -= 10 if sig["boiler"] else 0               # 저작권 동의서(CCL) 페이지
    return s, sig


def clean_block(page):
    """페이지 → 초록 본문 정리: 쪽번호 단독줄·점 리더 줄 제거, 공백 접기(한 문단화)."""
    lines = [ln for ln in page.splitlines()
             if not PAGENO_LINE.match(ln) and not DOT_LEADER.search(ln)]
    return " ".join(" ".join(lines).split())


def extract_keywords(text):
    m = KEYWORD_LINE.search(text)
    return " ".join(m.group(1).split()).strip(" .+·ㆍ::-") if m else None


def find_abstract(pages):
    """페이지 목록 → (초록 텍스트, 키워드, 판별 리포트) | (None, None, 리포트).
    후보 창(앞 15p + 뒤 5p)에서 최고점 페이지 선택, 임계 미달이면 fail-closed(None).
    헤딩 줄이 있으면 그 아래부터(학술지 p.1의 저널 헤더·저자 줄 배제).
    연속 규칙(최대 +CONTINUE_MAX p): 키워드 표기가 아직 없고, 다음 페이지가 장 표제로
    시작하지 않고, 서술 밀도 ≥3·점 리더 0이면 이어붙임. 이어붙인 페이지가 짧으면
    (<SHORT_TAIL_CHARS) 초록 꼬리로 보고 종료(실측: 학위논문 초록 마지막 장은 짧다).
    마지막에 키워드 표기(주요어·주제어·Keywords…) 위치에서 절단 — 서론 삼킴 방지."""
    n = len(pages)
    idxs = list(range(min(CANDIDATE_HEAD, n))) + [i for i in range(max(0, n - CANDIDATE_TAIL), n)]
    scored = []
    for i in sorted(set(idxs)):
        s, sig = page_score(pages[i])
        scored.append((s, i, sig))
    best_s, best_i, best_sig = max(scored, key=lambda t: (t[0], -t[1]))
    report = {"best_page": best_i + 1, "score": best_s, "signals": best_sig}
    if best_s < ABSTRACT_MIN_SCORE:
        return None, None, report
    lines = pages[best_i].splitlines()
    h = heading_pos(pages[best_i])
    parts = [clean_block("\n".join(lines[h + 1:]) if h is not None else pages[best_i])]
    kw_pages = [pages[best_i]]
    j = best_i + 1
    while (j < n and j - best_i <= CONTINUE_MAX and len(" ".join(parts)) < ABSTRACT_MAX_CHARS
           and not KEYWORD_CUT.search(" ".join(parts)) and not chapter_start(pages[j])):
        s_next, sig_next = page_score(pages[j])
        if sig_next["leaders"] > 0 or sig_next["narrative"] < 3:
            break
        parts.append(clean_block(pages[j]))
        kw_pages.append(pages[j])
        report["continued_to"] = j + 1
        j += 1
        if sig_next["chars"] < SHORT_TAIL_CHARS:
            break
    block = " ".join(parts)
    m = KEYWORD_CUT.search(block)
    if m:
        block = block[:m.start()]
    block = " ".join(block.split())[:ABSTRACT_MAX_CHARS]
    report["final_chars"] = len(block)
    if len(block) < 200:                          # 절단 후 잔여가 초록일 수 없는 길이
        return None, None, report
    kw = None
    for pg in kw_pages:
        kw = extract_keywords(pg)
        if kw:
            break
    return block, kw, report


# ── 외부 CLI 래퍼 (self-test 비대상 — 순수 로직과 분리) ────────────────

def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def font_count(pdf):
    r = _run(["pdffonts", str(pdf)])
    return sum(1 for ln in r.stdout.splitlines()[2:] if ln.strip())


def extract_text(pdf):
    r = _run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"])
    return r.stdout if r.returncode == 0 else ""


def ocr_pdf(pdf, lang):
    """스캔본 OCR: pdftoppm -r 300 -gray → tesseract -l <lang> 페이지별 → \\f 연결."""
    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract 미설치 — OCR 불가 (brew install tesseract tesseract-lang)")
    with tempfile.TemporaryDirectory() as td:
        _run(["pdftoppm", "-r", OCR_DPI, "-gray", "-png", str(pdf), f"{td}/pg"])
        pngs = sorted(Path(td).glob("pg*.png"))
        if not pngs:
            raise RuntimeError("pdftoppm 렌더 실패(페이지 0)")
        out = []
        for p in pngs:
            r = _run(["tesseract", str(p), "stdout", "-l", lang, "--psm", "3"])
            if r.returncode != 0:
                raise RuntimeError(f"tesseract 실패 p.{len(out)+1}: {r.stderr.strip()[:120]}")
            out.append(r.stdout)
        return "\f".join(out)


def ingest_pdf(pdf, min_chars, ocr_lang):
    """PDF 1편 → (entry dict, 전문 텍스트, 판별 리포트). 실패는 RuntimeError(사유)."""
    raw = extract_text(pdf)
    stripped = len(re.sub(r"\s", "", raw))
    fonts = font_count(pdf)
    if fonts == 0 or stripped < min_chars:
        grade = "ocr_scan"
        raw = ocr_pdf(pdf, ocr_lang)                 # 함정 2 — 스캔본 분기
    else:
        grade = "pdf_verbatim"
    text = preprocess(raw)
    pages = text.split("\f")
    abstract, kw, report = find_abstract(pages)
    if not abstract:
        raise RuntimeError(f"초록 미판별(최고점 p.{report['best_page']} "
                           f"score {report['score']} < {ABSTRACT_MIN_SCORE})")
    entry = {"id": slugify(pdf.stem), "title": unicodedata.normalize("NFC", pdf.stem),
             "abstract": abstract, "source_grade": grade,
             "source_file": unicodedata.normalize("NFC", pdf.name),
             "pages": len(pages), "ingested_at": date.today().isoformat()}
    if kw:
        entry["keywords"] = kw
    return entry, text, report


def merge_corpus(existing, new_entries, force=False):
    """id 기준 병합 — 기존 id 스킵(멱등), force면 교체. (병합본, 스킵 id 목록) 반환."""
    by_id = {e["id"]: dict(e) for e in existing}
    skipped = []
    for e in new_entries:
        if e["id"] in by_id and not force:
            skipped.append(e["id"])
            continue
        by_id[e["id"]] = e
    return list(by_id.values()), skipped


def run(pdf_dir, workspace, min_chars=500, ocr_lang="kor+eng", force=False,
        allow_partial=False, show_abstracts=False):
    pdf_dir, ws = Path(pdf_dir), Path(workspace)
    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        print(f"[build_corpus] PDF 없음: {pdf_dir}", file=sys.stderr)
        return 2
    corpus_path = ws / CORPUS_REL
    src_dir = ws / SRC_REL
    existing = json.loads(corpus_path.read_text(encoding="utf-8")) if corpus_path.exists() else []
    have = {e["id"] for e in existing}

    entries, texts, failures = [], {}, []
    for pdf in pdfs:
        sid = slugify(pdf.stem)
        if sid in have and not force:
            print(f"  [스킵] {sid} (기존 반입분)")
            continue
        try:
            entry, text, report = ingest_pdf(pdf, min_chars, ocr_lang)
            entries.append(entry)
            texts[entry["id"]] = text
            cont = f"→p.{report['continued_to']}" if "continued_to" in report else ""
            print(f"  [OK] {entry['id']} · {entry['source_grade']} · {entry['pages']}p · "
                  f"초록 p.{report['best_page']}{cont} (score {report['score']}) · "
                  f"초록 {len(entry['abstract'])}자")
            if show_abstracts:
                print(f"       제목: {entry['title']}")
                print(f"       초록: {entry['abstract']}")
                if entry.get("keywords"):
                    print(f"       주요어: {entry['keywords']}")
        except RuntimeError as e:
            failures.append((pdf.name, str(e)))
            print(f"  [FAIL] {pdf.name}: {e}", file=sys.stderr)

    if failures and not allow_partial:
        print(f"\n[build_corpus] fail-closed: {len(failures)}편 실패 — corpus 미기록. "
              f"--allow-partial 로 성공분만 반입 가능.", file=sys.stderr)
        for name, why in failures:
            print(f"  - {name}: {why}", file=sys.stderr)
        return 1
    if entries:
        merged, skipped = merge_corpus(existing, entries, force)
        src_dir.mkdir(parents=True, exist_ok=True)
        corpus_path.parent.mkdir(parents=True, exist_ok=True)
        for sid, text in texts.items():
            (src_dir / f"{sid}.txt").write_text(text, encoding="utf-8")
        corpus_path.write_text(json.dumps(merged, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"\n코퍼스: {len(merged)}편 (신규 {len(entries)} · 스킵 {len(skipped)}) → {corpus_path}")
    ocr_n = sum(1 for e in entries if e["source_grade"] == "ocr_scan")
    print(f"스캔본(OCR): 신규 {len(entries)}편 중 {ocr_n}편 · 실패 {len(failures)}편")
    return 1 if failures else 0


# ── self-test (외부 CLI 0 — 순수 함수만) ───────────────────────────────

_TOC_PAGE = ("목    차\n제1장 서론 ······················ 1\n"
             "제2장 이론적 고찰 · · · · · · · · · · 5\n제3장 분석 ················ 20\n"
             "<표 1> 기술통계 ··············· 22\n국문초록 ················· v\n")
_ABS_PAGE = ("국 문 초 록\n본 연구는 한강 조망이 아파트 매매가격에 미치는 영향을 분석하였다. "
             "서울시 한강변 아파트 단지의 실거래 자료를 수집하여 헤도닉 가격모형을 적용한 결과 "
             "조망 프리미엄은 15.3%로 추정되었다. 층별 효과는 고층에서 뚜렷하였다. "
             "조망 정도를 세 단계로 구분하여 비교한 결과 완전 조망 세대의 프리미엄이 가장 높았고 "
             "부분 조망 세대는 절반 수준에 머물렀다. 일조권 변수는 통계적으로 유의하지 않았다. "
             "이러한 결과는 조망권 가치 평가와 재건축 사업의 보상 산정에 활용될 수 있다. "
             "본 연구의 결과를 바탕으로 정책적 시사점을 제시하였다.\n"
             "주요어: 한강 조망, 아파트 가격, 헤도닉 모형\n- v -\n")
_BODY_PAGE = ("제3장 실증분석\n변수 X1 0.913 0.874 1.203 0.331 2.115 0.774 8.113 0.221 "
              "930.5 12.7 44.1 0.021 0.913 1.11 2.22 3.33 4.44 5.55 6.66 7.77\n")
# 실측 회귀 픽스처 — 시범 3편에서 실제로 밟은 케이스들
_ABS_A = ("국문초록\n한강 조망권과 일조권이 아파트 가격에 미치는 영향\n"
          "본 연구는 한강 조망권과 일조권이 아파트 가격에 미치는 영향의 크기를 동시에 비교 "
          "분석하였다. 특성감안가격모형으로 회귀분석을 실시하였다. 가격자료는 25개 아파트단지의 "
          "138개 아파트를 현지 조사하여 평가한 가격으로 분석하였다. 종속변수는 평당가격을 로그 "
          "변환하였다. 표준화 베타계수는 한강조망이 0.217로 일조의 0.102를 능가하는 것으로 "
          "분석되었다. 수정결정계수는 0.913으로 설명력이 높았다.\n- v -\n")
_ABS_B = ("아파트의 북향 배치는 거실을 북향으로 배치하는 것이다. 한강변 아파트는 면적이 큰 "
          "관계로 일조량은 부족하지 않다. 도시이미지를 향상시키는 정책이 요망된다.\n"
          "주제어 :한강 조망권,조망권,조망가치,일조권,경관.\n- vi -\n")
_CHAP_PAGE = ("제1장 서 론\n제1절 연구의 배경 및 목적\n한강이 서울의 중심부를 흐르고 있다. "
              "주변은 아파트단지로 구성되어 있다. 도시 미관을 해치고 있다. 연구가 필요하다. "
              "가격 차이가 크다. 배치를 연구하였다.\n")
_CCL_PAGE = ("저작자표시-비영리-변경금지 2.0 대한민국 이용자는 아래의 조건을 따르는 경우에 "
             "한하여 자유롭게 이 저작물을 복제, 배포, 전송, 전시, 공연 및 방송할 수 있습니다. "
             "이것은 이용허락규약(Legal Code)을 이해하기 쉽게 요약한 것입니다. 저작권법에 따른 "
             "이용자의 권리는 위의 내용에 의하여 영향을 받지 않습니다. 조건을 명확하게 나타내어야 "
             "합니다. 권리자로부터 별도의 허가를 받으면 조건들이 적용되지 않습니다.\n")
_ENG_PAGE = ("Journal of Korea Planning Vol.38 2003\n한강수변 아파트 가격 분석\n오동훈 ㆍ 이찬범\n"
             "Abstract\n"
             "The purpose of this study is to review the effects of the view factor on the "
             "price of riverside apartments. The real sale prices of 285 apartment units were "
             "used to find the proper price model by hedonic approach. The result shows the "
             "higher effect on housing price when the story factor was set as a continuous "
             "variable. The finding proves the necessity of analyzing both factors together.\n"
             "Keywords + Riverside Apartment, View Factor\nⅠ. 서론\n서울에 있는 아파트단지들의 "
             "대부분이 남향을 중시하여 격자형 일렬배치를 하고 있다.\n")


def _self_test():
    f = []
    # 슬러그: NFC(NFD 입력)·공백·괄호 처리 — 함정 8
    nfd = unicodedata.normalize("NFD", "한강변 연구(최종) [v2]")
    s = slugify(nfd)
    if s != "한강변_연구_최종_v2" or unicodedata.normalize("NFC", s) != s:
        f.append(f"슬러그 오류: {s!r}")
    if re.search(r"[\s(]", s):
        f.append(f"슬러그에 SOURCE_PDF_LINE 단절 문자 잔존: {s!r}")
    # 전처리: 함정 3(소수점 줄바꿈)·함정 4(천단위 콤마)·\f 보존
    p = preprocess("계수 0.\n   913 이고 가격 30,000천원\f다음")
    if "0.913" not in p or "30000" not in p or "\f" not in p:
        f.append(f"전처리 오류: {p!r}")
    # 초록 판별: 목차·본문표 페이지를 제치고 초록 페이지 선택 + 주요어 추출
    abs_, kw, rep = find_abstract([_TOC_PAGE, _ABS_PAGE, _BODY_PAGE])
    if not abs_ or "15.3%" not in abs_ or rep["best_page"] != 2:
        f.append(f"초록 판별 오류: page={rep} abs={abs_ and abs_[:50]!r}")
    if not kw or "한강 조망" not in kw:
        f.append(f"주요어 추출 오류: {kw!r}")
    if abs_ and ("- v -" in abs_ or "·····" in abs_):
        f.append(f"초록 정리(쪽번호·점리더) 오류: {abs_!r}")
    # fail-closed: 초록 성격 페이지가 없으면 None
    none_abs, _, rep2 = find_abstract([_TOC_PAGE, _BODY_PAGE])
    if none_abs is not None:
        f.append(f"fail-closed 미작동: {rep2}")
    # 목차 페이지의 '국문초록' 글자에 낚이지 않는가 (함정 7 — 제목 앵커 불신)
    s_toc, _ = page_score(_TOC_PAGE)
    s_abs, _ = page_score(_ABS_PAGE)
    if s_toc >= s_abs:
        f.append(f"목차({s_toc}) ≥ 초록({s_abs}) — 점 리더 페널티 부족")
    # 실측 회귀: 본문 인라인 '요약' 단어는 헤딩이 아니다 (2편 p.13 오판)
    _, sig_inline = page_score("선행연구를 살펴본다. 제4장에서는 요약내용과 결론을 말한다. "
                               "분석을 수행하였다. 결과를 정리하였다. 의의를 서술하였다.\n")
    if sig_inline["mark"]:
        f.append("본문 인라인 '요약'을 헤딩으로 오판")
    # 실측 회귀: 저작권 동의서(CCL) 페이지는 강한 음수 (2편 p.1)
    s_ccl, _ = page_score(_CCL_PAGE)
    if s_ccl >= 0:
        f.append(f"CCL 동의서 페널티 부족: {s_ccl}")
    # 실측 회귀: 주제어 절단 + 장 표제 정지 (1편 서론 삼킴)
    abs2, kw2, rep2b = find_abstract([_TOC_PAGE, _ABS_A, _ABS_B, _CHAP_PAGE])
    if not abs2 or rep2b["best_page"] != 2 or rep2b.get("continued_to") != 3:
        f.append(f"연속 규칙 오류: {rep2b}")
    if abs2 and ("주제어" in abs2 or "제1장" in abs2 or "서 론" in abs2):
        f.append(f"주제어 절단/서론 정지 실패: {abs2[-120:]!r}")
    if not kw2 or "한강 조망권" not in kw2:
        f.append(f"주제어 키워드 추출 오류: {kw2!r}")
    # 실측 회귀: 영문 초록(학술지) — Abstract 헤딩 아래부터, Keywords에서 절단 (3편 p.1)
    abs3, kw3, rep3 = find_abstract([_ENG_PAGE, _BODY_PAGE])
    if not abs3 or not abs3.startswith("The purpose"):
        f.append(f"영문 초록 시작점 오류(저널 헤더 미제거): {abs3 and abs3[:60]!r}")
    if abs3 and ("Keywords" in abs3 or "서론" in abs3 or "Journal" in abs3):
        f.append(f"영문 초록 절단 오류: {abs3!r}")
    if not kw3 or "View Factor" not in kw3 or kw3.startswith("+"):
        f.append(f"영문 키워드 추출 오류: {kw3!r}")
    # 병합: 멱등 스킵·force 교체
    old = [{"id": "a", "title": "구판"}]
    merged, skipped = merge_corpus(old, [{"id": "a", "title": "신판"}, {"id": "b", "title": "b"}])
    if skipped != ["a"] or {e["id"]: e["title"] for e in merged}["a"] != "구판":
        f.append(f"병합 스킵 오류: {merged} {skipped}")
    merged_f, _ = merge_corpus(old, [{"id": "a", "title": "신판"}], force=True)
    if {e["id"]: e["title"] for e in merged_f}["a"] != "신판":
        f.append(f"병합 force 오류: {merged_f}")
    if f:
        print("SELF-TEST FAIL:")
        for x in f:
            print("  -", x)
        return 1
    print("SELF-TEST PASS")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", help="논문 PDF 폴더")
    ap.add_argument("--workspace", default=".", help="워크스페이스 루트 (60-data/ 하위에 기록)")
    ap.add_argument("--min-chars", type=int, default=500, help="스캔본 판정 추출문자 임계(함정 2)")
    ap.add_argument("--ocr-lang", default="kor+eng",
                    help="tesseract 언어 (기본 kor+eng — kor 단독은 영문 초록·수치를 부순다, 실측)")
    ap.add_argument("--force", action="store_true", help="기존 id 재반입(교체)")
    ap.add_argument("--allow-partial", action="store_true",
                    help="실패 편이 있어도 성공분 반입(실패 목록은 출력 — 기본은 fail-closed 중단)")
    ap.add_argument("--show-abstracts", action="store_true", help="추출 초록 전문 출력(눈검수용)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return _self_test()
    if not args.pdf_dir:
        ap.error("--pdf-dir 필요 (또는 --self-test)")
    for tool in ("pdftotext", "pdffonts", "pdftoppm"):
        if not shutil.which(tool):
            print(f"[build_corpus] {tool} 미설치 (brew install poppler)", file=sys.stderr)
            return 2
    return run(args.pdf_dir, args.workspace, args.min_chars, args.ocr_lang,
               args.force, args.allow_partial, args.show_abstracts)


if __name__ == "__main__":
    sys.exit(main())
