# PROJECT STATUS

> 국문 부동산 논문 지식베이스 — 배포본. 논문을 넣기 전 **빈 상태**로 시작합니다.
> 스크립트는 이 저장소의 `scripts/`, 데이터는 `workspace/`.

| 항목 | 상태 |
|---|---|
| taxonomy 다이얼 | 초안 v0 (`workspace/00-system/taxonomy.json`) — 관심 주제로 조정 |
| 코퍼스 | 비어 있음 — `논문넣기/`에 PDF를 넣고 반입 |
| 위키 정본 | 비어 있음 — 요약·검수·승격 후 축적 |

## 사용 (저장소 루트에서)
```
# 1) 반입 (논문넣기/의 PDF → 코퍼스)
python3 scripts/build_corpus.py --pdf-dir 논문넣기 --workspace workspace --show-abstracts

# 2) 분류
python3 scripts/classify.py --workspace workspace

# 3) 검수 (요약 작성 후 — producer≠evaluator)
python3 scripts/verify_summaries.py --dir workspace/40-drafts/<배치> --corpus workspace/60-data/corpus.json --source-dir workspace/60-data/src --coverage-threshold 0.3

# 4) 승격 (검수 전건 PASS 후 — 게이트가 검수 자체 재실행)
python3 scripts/wiki_promote.py --workspace workspace workspace/40-drafts/<배치>/<id>.md --apply

# 5) 질의
python3 scripts/wiki_query.py --workspace workspace "<질문>"
```
일상 사용은 Claude Code에게 자연어로("반입·요약해줘", "OO 질의해줘") 시키거나
`설치.command`·`질문하기.command`를 더블클릭. 자세한 건 `시작하기.md`.
