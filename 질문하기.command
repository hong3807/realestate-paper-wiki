#!/bin/bash
# 부동산 논문 위키 — 질문하기 (Mac 더블클릭)
cd "$(dirname "$0")" || exit 1
echo "════════════════════════════════════════"
echo "  부동산 논문 위키에 질문하기"
echo "════════════════════════════════════════"
echo "  예: 한강 조망 프리미엄은 일조권보다 얼마나 큰가?"
echo ""
read -r -p "질문: " q
if [ -z "$q" ]; then
  echo "질문이 비어 있습니다."
  read -n1 -r -p "엔터를 누르면 닫힙니다..."; exit 0
fi
echo ""
out=$(python3 scripts/wiki_query.py --workspace workspace "$q" 2>&1)
echo "$out"
rel=$(printf '%s\n' "$out" | sed -n 's/^리포트: //p')
if [ -n "$rel" ] && [ -f "$rel" ]; then
  echo ""
  echo "답변 리포트를 엽니다..."
  open "$rel"
else
  echo "(관련 논문을 찾지 못했거나 리포트 생성에 실패했습니다.)"
fi
echo ""
read -n1 -r -p "엔터를 누르면 닫힙니다..."
