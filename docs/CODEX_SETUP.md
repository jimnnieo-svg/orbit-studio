> 현재 프로젝트는 이미 GitHub에서 복제되어 있습니다. 저장소를 재초기화하거나 중복 복제하지 않습니다. 아래 내용은 최초 MVP 이식 당시 기록입니다. 현재 클라우드 서비스 배포·업데이트 절차는 [CLOUD_OPERATIONS.md](CLOUD_OPERATIONS.md)를 따릅니다.

# Codex Cloud / GitHub 연결 안내

1. GitHub에서 `jimnnieo-svg/orbit-studio` **Private** 저장소 생성 (비공개 유지).
2. 이 ZIP을 풀어 **내용물**(`app`, `web`, `tests`, `README.md`, `.gitignore`, `AGENTS.md` 등)을 저장소 루트에 커밋. ZIP 파일 자체만 업로드하지 않기.
3. Codex Cloud 환경 설정에서 GitHub 연결을 승인하고 해당 저장소를 선택. 처음에 보이지 않으면 GitHub 앱의 리포지터리 접근 범위에 추가.
4. Python 3.11~3.13 환경을 선택하거나 제공되는 Python을 확인.
5. 설치 및 점검: `python -m pip install -r requirements.txt && python -m pytest tests -q`.
6. 애플리케이션 사용 시 `python launch.py`; 앱은 `http://127.0.0.1:8765` 로컬 전용이며 Codex Cloud에서는 로컬 컴퓨터처럼 브라우저로 직접 노출되지 않을 수 있음.
7. API 키는 필요할 때에만 별도 비밀 설정으로 저장. 저장소에 업로드 금지.

### 저장소 업로드용 ZIP과 원본 v0.1의 차이

원본에서 실물 상품 샘플 JPG 3개만 의도적으로 제외했고, 개인정보·자격증명 파일을 Git에서 제외하도록 `.gitignore`를 보강했습니다. `AGENTS.md`와 이 설정 문서를 추가했습니다. 기존 프로그램 코드는 보존했습니다.

기존 `BUILD_NOTES.txt`의 테스트 PASS는 과거 기록입니다. 새 환경에서 다시 실행한 결과와 혼동하지 마세요.
