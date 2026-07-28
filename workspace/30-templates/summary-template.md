---
id: <논문-슬러그>              # 파일명 stem과 동일 (build_corpus가 부여한 id)
title: <논문 제목>
created: <YYYY-MM-DD>
tags: [<키워드1>, <키워드2>]
source: <출처 표기 — 예: 학위논문 PDF, 국문초록 p.v>
source_grade: pdf_verbatim    # 스캔본이면 ocr_scan
confidence: 0.7
---

## Compiled Truth

## Summary
- **문제**: <이 논문이 답하려는 질문> (p.<쪽>)
- **방법**: <데이터·표본·분석방법> (p.<쪽>)
- **핵심결과**: <가장 중요한 수치 결과 — 원문에 실재하는 값만> (p.<쪽>)
- **한계**: <표본·기간·방법의 한계> (p.<쪽>)

## Why
<이 논문이 업무에 왜 쓸모 있는지 한두 문장>

## Evidence
- <수치 needle 1 — 원문 `workspace/60-data/src/<id>.txt` 에 실재하는 값> (p.<쪽>)
- <수치 needle 2> (p.<쪽>)
- <수치 needle 3> (p.<쪽>)
# 페이지 인용 3개 이상 필수. 모든 수치는 원문 grep 대조를 통과해야 함(지어내면 검수 FAIL·승격 거부).

source_pdf: <논문-슬러그>.pdf

## Timeline
- <YYYY-MM-DD> 요약 최초 작성 — producer≠evaluator: 만든 세션이 자기 요약을 "통과"라 선언하지 않는다.
