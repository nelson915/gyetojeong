# 계투정 공개판

[GitHub Pages](https://nelson915.github.io/gyetojeong/)에서 `gh-pages` 브랜치 최상위 폴더를 제공합니다. 직접 올린 파일은 Web Worker의 Pyodide 가상 파일 시스템에서 처리합니다. Python 서버 없이 정간보와 HWPX를 생성합니다. 설치판의 PDF, 사진 인식은 공개판에 포함하지 않습니다.

## 빌드 및 검증

저장소 최상위 폴더에서 Python 3.10 이상으로 실행합니다. 브라우저 검증에는 프로젝트의 Playwright와 Chromium이 필요합니다. 첫 빌드는 `runtime.lock`에 고정한 파일을 내려받아 SHA-256을 대조합니다.

```sh
git fetch origin gh-pages
git worktree add -b site-update ../public-site origin/gh-pages
python3 website/build.py ../public-site
python3 website/check.py ../public-site
```

이미 배포용 작업 폴더가 있다면 최신 gh-pages와 동기화한 뒤 마지막 두 명령을 실행합니다. 검증은 로컬 정적 서버에서 모바일 예제, HWPX 다운로드, 홈 복귀, 엑셀·MusicXML 변환과 이조를 확인합니다.

## 배포

빌드 결과를 검토하고 배포용 작업 폴더에서 변경분을 커밋한 뒤 `git push origin HEAD:gh-pages`를 실행합니다. 소스 브랜치만 수정하면 서비스에는 자동 반영되지 않습니다. GitHub의 Pages 배포 상태와 공개 주소를 확인하세요.
