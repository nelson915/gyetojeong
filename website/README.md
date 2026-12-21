# 계투정 공개판

[GitHub Pages](https://nelson915.github.io/gyetojeong/)에서 검증을 통과한 `main`의 빌드 결과를 제공합니다. 직접 올린 파일은 Web Worker의 Pyodide 가상 파일 시스템에서 처리합니다. Python 서버 없이 정간보와 HWPX를 생성합니다. 설치판의 PDF, 사진 인식은 공개판에 포함하지 않습니다.

## 자동 테스트와 배포

[GitHub Actions 실행 기록](https://github.com/nelson915/gyetojeong/actions/workflows/site.yml)에서 테스트와 배포 결과를 확인하세요.

- `work`와 `main`에 푸시하거나 `main`을 대상으로 풀 리퀘스트를 열고 수정하면 Python 테스트와 Chromium 검증을 실행합니다.
- `main`의 최신 커밋만 테스트를 통과한 빌드 결과를 GitHub Pages에 배포합니다. 테스트가 실패하면 기존 사이트를 유지합니다.
- 수동 재실행은 Actions → Test and publish → Run workflow에서 브랜치를 선택하세요. 배포하려면 `main`을 선택합니다.
- 저장소 Settings → Pages → Build and deployment → Source는 **GitHub Actions**로 설정합니다. 기존 `gh-pages` 브랜치는 이전 배포본을 보관합니다.

## 로컬 검증

Python 3.12 환경에서 저장소 최상위 폴더를 열고 실행하세요. 첫 빌드는 `runtime.lock`에 고정한 파일을 내려받아 SHA-256을 대조합니다.

```sh
python3 -m pip install -r requirements-scan.txt
python3 -m playwright install chromium
python3 -m unittest discover -v
python3 website/build.py ../public-site-check
python3 website/check.py ../public-site-check
```

공개판 검증은 로컬 정적 서버에서 모바일 예제, HWPX 다운로드, 홈 복귀, 엑셀·MusicXML 변환과 이조를 확인합니다.
