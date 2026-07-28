#!/bin/bash
# 부동산 논문 위키 — 일회성 설치 (Mac 더블클릭)
cd "$(dirname "$0")" || exit 1
echo "════════════════════════════════════════"
echo "  부동산 논문 위키 — 설치를 시작합니다"
echo "════════════════════════════════════════"
echo ""

# 1) python3 확인
if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ python3가 없습니다."
  echo "   터미널에 'xcode-select --install' 을 실행하거나 https://www.python.org 에서"
  echo "   Python을 설치한 뒤 이 파일을 다시 더블클릭하세요."
  read -n1 -r -p "엔터를 누르면 닫힙니다..."; exit 1
fi
echo "✅ python3 확인"

# 2) Homebrew 확인 (없으면 사용자가 직접 설치해야 함 — 비밀번호 필요)
if ! command -v brew >/dev/null 2>&1; then
  echo ""
  echo "❌ Homebrew(brew)가 없습니다. 아래 한 줄을 '터미널'에 붙여 설치한 뒤"
  echo "   (설치 중 Mac 비밀번호를 물어봅니다), 이 파일을 다시 더블클릭하세요:"
  echo ""
  echo '   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
  echo ""
  read -n1 -r -p "엔터를 누르면 닫힙니다..."; exit 1
fi
echo "✅ Homebrew 확인"

# 3) PDF 도구 + 한국어 OCR 설치 (이미 있으면 그대로 통과 — 재실행 안전)
echo ""
echo "PDF·OCR 도구를 설치/확인합니다. 몇 분 걸릴 수 있어요..."
brew install poppler tesseract tesseract-lang

# 4) 한국어 OCR 데이터 확인
if tesseract --list-langs 2>/dev/null | grep -qx kor; then
  echo "✅ 한국어 OCR(kor) 준비 완료"
else
  echo "⚠️  한국어 OCR 데이터(kor)가 보이지 않습니다 — 스캔 논문 처리에 필요합니다."
  echo "    'brew reinstall tesseract-lang' 을 실행해 보세요."
fi

# 5) 파이프라인 자체 점검
if python3 scripts/build_corpus.py --self-test >/dev/null 2>&1; then
  echo "✅ 파이프라인 자체 점검 통과"
else
  echo "⚠️  자체 점검 실패 — 개발자에게 문의하세요."
fi

# 6) 위키 검색 색인 생성 (clone 직후 '질문하기'가 바로 되도록)
python3 scripts/wiki_index.py --workspace workspace >/dev/null 2>&1 && echo "✅ 위키 검색 색인 준비 완료"

echo ""
echo "════════════════════════════════════════"
echo "  설치 완료! '시작하기.md' 를 열어보세요."
echo "════════════════════════════════════════"
read -n1 -r -p "엔터를 누르면 닫힙니다..."
