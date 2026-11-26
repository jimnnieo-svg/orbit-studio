# 비공개 GitHub 백업 승인 검토

검토일: 2026-11-27. **아직 Push하지 않았다.**

대상 저장소: `jimnnieo-svg/orbit-studio` — GitHub 공식 커넥터로 PRIVATE 및 admin/push 권한 재확인.
제안 신규 백업 브랜치: `codex/backup-orbit-final-ax-20261127`.
로컬 브랜치: `codex/orbit-studio-final-integration`. 최종 승인 SHA는 이 문서를 포함한 커밋 완료 후 사용자에게 보고한 전체 HEAD를 기준으로 고정한다.

## 전송 범위

원격 `main`: `bcd8e7e4d900e1e23014b8b5dc6041fc5cbe911d`.
기존 원격 백업: `22d91fbfe15d0ef5db170f3db948c408223f6b19`.
원격 두 참조를 fetch하여 대조한 결과, 이번 변경 이전의 미푸시 커밋은 `12a1dfe9d10c35dc35684d3579b724cd922fb99a` 한 개다. 여기에 본 최종 통합 커밋 한 개가 추가된다. 공통 조상 이력은 이미 원격 백업에 있다. 기존 backup/main 브랜치를 변경하지 않고 신규 브랜치에만 일반 Push할 계획이다.

## 보안 및 개인정보 검토

Git 전체 HEAD 이력의 고유 텍스트 객체와 신규 추적 대상 파일을 검사했다. 키 형태·개인키 헤더·인증 URL·하드코딩 비밀번호·주민번호·휴대폰 번호 패턴을 확인한다. `evidence/security-review.json`에 값 없이 위치/지문을 기록한다. 경고4건은 `scripts/ax_browser_e2e.py:23`, `tests/test_cloud.py:31`의 가상 테스트용 비밀번호가 이력/현재본에서 각각 탐지된 것으로 확인했다. 실제 서비스 인증정보는 아니다. 이 검사는 모든 비밀/개인정보 부재를 수학적으로 보증하는 도구가 아니며 바이너리는 별도 검토했다.

새 PNG는 이번 가상 상품/주문으로 직접 만든 화면이며 XLSX는 개인정보 없는 fixture다. 이전 PNG/XLSX는 이미 검토된 가상 테스트 증빙이다. 사용자 DB, 상품 원본 사진, 환경파일, 인증 토큰, .venv, node_modules, 로컬 R2/D1, 실제 백업 파일, 후보 아카이브는 Git 추적 대상이 아니다. Git 저자 메타데이터는 유지한다.

## 공식 Sites 저장과의 구분

사용자가 승인한 **공식 Sites 후보 저장**은 완료했다. Sites 전용 소스 커밋 `d5b688d99082aea959cc100d48a732ad91ff09fd`와 미게시 버전1이며, GitHub 개인 저장소에 대한 Push 승인을 대신하지 않는다. Sites 임시 패키징에는 소스135개/1,055,715바이트만 복사했고 기존 Git 이력·사용자 자료는 포함하지 않았다. 원격 실제 게시와 비용 조건은 별도 승인 단계다.

## 승인 후 실행할 방식

승인한 HEAD가 그대로인지 확인하고, PRIVATE 상태 및 신규 백업 브랜치 부재를 다시 조회한다. 아래 `APPROVED_SHA`는 최종 보고의 전체 SHA로 고정한다. force, main 병합, 기존 브랜치 덮어쓰기를 사용하지 않는다.

```powershell
git -C "C:\Users\USER\Documents\orbit-studio" push origin APPROVED_SHA:refs/heads/codex/backup-orbit-final-ax-20261127
```

Push 후 원격 SHA/트리를 재확인한다. 원본 로컬 소스·Git·DB·사진 삭제는 승인 범위가 아니다.

## 이번 최종 통합 변경 파일

- `docs/FINAL_AX_INTEGRATION.md`
- `docs/PORTFOLIO_CASE_STUDY.md`
- `docs/PUSH_REVIEW_FINAL_AX.md`
- `docs/evidence/final-integration-results.json`
- `docs/evidence/security-review.json`
- `docs/evidence/sites-ax-browser-results.json`
- `docs/evidence/sites-ax-dashboard.png`
- `docs/evidence/sites-ax-mobile.png`
- `docs/evidence/sites-ax-order-review.png`
- `docs/evidence/sites-browser-results.json`
- `docs/evidence/sites-image-studio.png`
- `docs/evidence/sites-mobile-products.png`
- `docs/evidence/sites-sales-dashboard.png`
- `docs/evidence/sites-source-inventory.json`
- `scripts/review_backup_scope.py`
- `scripts/sites_ax_browser_e2e.py`
- `scripts/sites_browser_e2e.py`
- `sites/.openai/hosting.json`
- `sites/README.md`
- `sites/app/ax-workspace.tsx`
- `sites/app/layout.tsx`
- `sites/app/page.tsx`
- `sites/app/studio.css`
- `sites/db/ax-schema.ts`
- `sites/db/schema.ts`
- `sites/drizzle/0001_ax_integration.sql`
- `sites/drizzle/meta/0001_snapshot.json`
- `sites/drizzle/meta/_journal.json`
- `sites/lib/access.ts`
- `sites/lib/ax-service.ts`
- `sites/lib/commerce.ts`
- `sites/lib/order-files.ts`
- `sites/lib/order-rules.ts`
- `sites/lib/service.ts`
- `sites/lib/split-backup.ts`
- `sites/package-lock.json`
- `sites/package.json`
- `sites/tests/ax-integration.test.mjs`
- `sites/tests/commerce.test.mjs`
- `sites/tests/fixtures/ax/channelA.csv`
- `sites/tests/fixtures/ax/channelB.xlsx`
- `sites/tests/fixtures/ax/channelC.csv`
