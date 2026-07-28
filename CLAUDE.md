# 부동산 논문 위키 — Claude Code 운영 안내

한국어 부동산 논문 PDF를 분류·요약·검수·축적하고 자연어로 질의하는 개인 지식베이스.
이 폴더를 Claude Code로 열었을 때의 운영 규약이다. **사용자는 기획자(비개발자)** 이며 너에게
자연어로 시킨다 — 터미널 명령은 **네가 대신 실행**하고, 결과를 사람이 읽을 말로 보고한다.

## 폴더 배치 (경로는 이 폴더 기준 상대경로)
- `논문넣기/` — 사용자가 PDF를 넣는 수신함.
- `scripts/` — 결정론 파이프라인(python3 표준 라이브러리 + poppler/tesseract). **플러그인 아님.**
- `workspace/` — 데이터: 코퍼스·위키 정본·초안. 모든 `--workspace` 인자는 `workspace`.
- `시작하기.md` — 사용자용 안내(사람이 읽음).

⚠ `/research-survey ...` 같은 플러그인 커맨드는 **존재하지 않는다**(안내 금지). 아래 스크립트를 직접 실행한다.

## 사용자 요청 → 실행 매핑
| 사용자가 이렇게 말하면 | 너가 하는 일 |
|---|---|
| "상태 알려줘" | PROJECT_STATUS·corpus·wiki notes 실측 후 정직 보고(추측 금지) |
| "논문 넣었어" / "새 논문 반입해줘" | 아래 **A**(반입) |
| "요약해서 위키에 올려줘" | 아래 **B**(요약→검수→승격) |
| "OO 질의해줘" / "OO 궁금해" | 아래 **C**(질의) |

### A. 반입 (논문넣기/ → 코퍼스)
```
python3 scripts/build_corpus.py --pdf-dir 논문넣기 --workspace workspace --show-abstracts
```
- 스캔본은 자동 OCR(kor+eng). 초록을 못 찾으면 **fail-closed로 멈추고 목록 출력** → 사용자에게 그대로 보고.
- 출력된 초록을 사용자에게 보여주고 **눈검수**(초록 첫/끝 문장이 원문과 맞는지, 목차·표 오염 없는지)를 요청한다.
- 이어서 분류: `python3 scripts/classify.py --workspace workspace`

### B. 요약 → 검수 → 승격
1. 코퍼스의 미요약 논문마다 `workspace/40-drafts/<배치이름>/<id>.md` 로 요약 작성.
   **규격**: frontmatter(`id`·`title`·`created`·`tags`·`source`·`source_grade`) + `## Compiled Truth` +
   `## Summary`(문제/방법/핵심결과/한계) + `## Why` + `## Evidence`(수치 + 페이지 인용 **3개 이상**) +
   `source_pdf: <id>.pdf` + `## Timeline`. **형식 예시: `workspace/30-templates/summary-template.md`.**
   ★ Evidence의 모든 수치는 원문(`workspace/60-data/src/<id>.txt`)에 실재하는 값만. **지어내지 말 것.**
2. 검수 — **producer≠evaluator**: 네가 만든 요약을 결정론 스크립트로 검사한다(네 판단으로 "통과" 선언 금지).
```
python3 scripts/verify_summaries.py --dir workspace/40-drafts/<배치이름> --corpus workspace/60-data/corpus.json --source-dir workspace/60-data/src --coverage-threshold 0.3
```
   `FAIL`이 있으면 요약을 **고쳐서 재검수**한다. 검사를 조용히 건너뛰지 않는다(fail-closed).
3. 전건 `PASS`면 승격(승격기가 검수를 **자체 재실행**하는 게이트 있음 — FAIL이면 자동 거부):
```
python3 scripts/wiki_promote.py --workspace workspace workspace/40-drafts/<배치이름>/<id>.md --apply
```
4. 색인 갱신: `python3 scripts/wiki_index.py --workspace workspace --audit` → `broken link 0` 확인.

### C. 질의
```
python3 scripts/wiki_query.py --workspace workspace "<사용자 질문>"
```
리포트(`workspace/20-knowledge-base/wiki/queries/`)를 읽고 **근거 발췌 + 페이지 인용**을 요약해 답한다.
⚠ 답이 질문과 무관하면(= 관련 논문 미보유) 그 사실을 **정직히** 말한다 — 억지로 갖다붙이지 않는다.

## 원칙 (반드시)
1. **수치는 출처가 전부** — Evidence의 숫자는 원문 grep 대조를 통과한 값만.
2. **producer≠evaluator** — 요약을 만든 세션이 자기 요약을 통과라 선언하지 않는다. `verify_summaries` 출력만 신뢰.
3. **fail-closed** — 검사를 조용히 건너뛰지 않는다.
4. 산출물은 이 폴더 안에만. 정본(`20-knowledge-base/wiki`) 직접 편집 금지 — 승격 게이트만.
5. **신뢰 경계**를 사용자에게 알린다: 검수는 "요약이 원문을 왜곡했는가"만 잡는다. **원논문 자체의 오류**나
   **OCR 스캔본(`source_grade: ocr_scan`)의 세부 수치**는 인용 전 원문 확인이 필요하다.

사용자(사람)용 안내는 `시작하기.md`.
