# 계투정 공개판

[GitHub Pages](https://nelson915.github.io/gyetojeong/)에서 검증을 통과한 `main`의 빌드 결과를 제공합니다. 직접 올린 파일은 Web Worker의 Pyodide 가상 파일 시스템에서 처리합니다. Python 서버 없이 정간보와 HWPX를 생성합니다. 디지털 PDF를 선택하면 [MuPDF.js 1.28.6](https://github.com/ArtifexSoftware/mupdf/tree/1.28.6)와 [PDF 판독기](pdf-reader.js)를 브라우저에서 불러옵니다. 배포 시 MuPDF의 AGPLv3 라이선스와 소스 링크를 사용 안내에 포함합니다. JPG·JPEG·PNG·WebP는 브라우저에서 흰 배경의 회색조 이미지로 변환해 그림 판독기로 읽습니다. 복잡한 스캔 악보는 설치판을 권장합니다.

## 자동 테스트와 배포

[GitHub Actions 실행 기록](https://github.com/nelson915/gyetojeong/actions/workflows/site.yml)에서 테스트와 배포 결과를 확인하세요.

- `work`와 `main`에 푸시하거나 `main`을 대상으로 풀 리퀘스트를 열고 수정하면 Python 테스트와 Chromium 검증을 실행합니다.
- `main`의 최신 커밋만 테스트를 통과한 빌드 결과를 GitHub Pages에 배포합니다. 테스트가 실패하면 기존 사이트를 유지합니다.
- 수동 재실행은 Actions → Test and publish → Run workflow에서 브랜치를 선택하세요. 배포하려면 `main`을 선택합니다.
- 배포는 GitHub Actions에서 Pages로 직접 진행합니다. 기존 브랜치 배포가 켜져 있다면 `gh-pages`에 직접 푸시해 자동 배포본을 덮어쓰지 않도록 주의하세요.

## 악보 인식 검증

공개판은 `engine.zip`에 포함된 [기호 인식 모델](../gyetojeong_file/symbols.json)을 브라우저에서 실행합니다. 모델을 변경했다면 [워크플로](../.github/workflows/site.yml)와 같은 조건으로 기존 두 글꼴의 고정 검증곡 16개를 비교하세요.

```sh
python3 -m omr generate omr-data/ci --train 0 --val 16 --test 0
python3 -m omr evaluate omr-data/ci --compare omr/baseline.json
```

MuseJazz와 Petaluma까지 확인하려면 [네 글꼴 시험 재현 방법](../docs/recognition.md#재현-방법)을 따르세요.

## 로컬 검증

Python 3.12 환경에서 저장소 최상위 폴더를 열고 실행하세요. 첫 빌드는 `runtime.lock`에 고정한 파일을 내려받아 SHA-256을 대조합니다.

```sh
python3 -m pip install -r requirements-scan.txt
python3 -m playwright install chromium
python3 -m unittest discover -v
python3 website/build.py ../public-site-check
python3 website/check.py ../public-site-check
```

공개판 검증은 로컬 정적 서버에서 모바일 예제, HWPX 다운로드, 홈 복귀, 엑셀·MusicXML 변환과 이조, 빈 PDF 오류 처리 및 합성 PDF의 음높이·길이와 원본 이미지를 확인합니다.
