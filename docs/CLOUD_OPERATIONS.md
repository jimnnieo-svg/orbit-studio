> **과거 클라우드 검토 기록:** 유료 호스팅 계획은 사용자 요청으로 보류되었습니다. 현재 무료 운영 조건·Sites 구현 범위는 [AX_STATUS_20261126.md](AX_STATUS_20261126.md)를 따릅니다. 아래 가격/배포 후보는 현재 승인된 운영 계획이 아닙니다.

# ORBIT STUDIO — 클라우드 전환과 운영 절차

검토일: 2026-11-26 (Asia/Seoul). 현재 상태는 **클라우드 전환 코드 구현 / 실제 배포 전**이다. 유료 가입, 원격 배포, 데이터 업로드, GitHub push, main 병합은 실행하지 않았다. 아래 원격 작업은 비용·계정·지역·공개 주소를 사용자에게 제시하고 승인받은 후 수행한다.

## 1. 기존 구조와 변경

| 계층 | 기존 MVP | 이번 변경 |
|---|---|---|
| 서버 | 로컬 FastAPI, import 시 DB 생성 | lifespan에서 설정 검증·초기화, 컨테이너 실행, `/healthz` |
| DB | SQLite 파일과 직접 SQL | SQLite 유지 + psycopg PostgreSQL 어댑터, 행 잠금, BIGINT 금액, DOUBLE PRECISION 비율 |
| 이미지 | 로컬 디렉터리가 유일한 저장소 | S3 호환 비공개 버킷을 영구 저장소로 사용, 로컬 디스크는 재생성 가능한 작업 캐시 |
| 접근 | 로그인 없음 | Argon2id 관리자 비밀번호, DB 기반 세션, 만료·로그아웃·비밀번호 변경 시 세션 무효화 |
| 보안 | localhost 전제 | 클라우드 필수 설정 누락 시 기동 거부, HTTPS origin·Host 검증, SameSite/HttpOnly/Secure 쿠키, Origin 검사 |
| 운영 | 수동 ZIP 백업 | 일관된 DB 스냅샷 + 파일 해시 백업, 별도 버킷 업로드 명령, 신규 대상으로만 복원 |
| 업데이트 | 로컬 코드 | GitHub CI, Docker 이미지, Render/Railway 설정, 승인 후 수동 배포 |

```mermaid
flowchart LR
    Browser[PC / 휴대폰 브라우저] -->|HTTPS| Edge[호스팅 TLS 프록시]
    Edge --> Auth[관리자 인증 / 접근 제어]
    Auth --> API[FastAPI · 단일 인스턴스]
    API --> PG[(PostgreSQL · 판매/재고/세션)]
    API --> Cache[임시 이미지 캐시 / Pillow / GrabCut]
    Cache --> S3[(비공개 S3 호환 스토리지)]
    Cron[승인 후 예약 백업 작업] --> PG
    Cron --> S3
    Cron --> Backup[(별도 비공개 백업 버킷)]
```

상품 사진을 AI로 다시 그리지 않는다. 원본 해시를 합성·검수 전에 검증한다. 누끼·완성본은 UUID 키로 새로 저장하며 원본을 덮어쓰지 않는다. 스토리지 업로드가 끝난 뒤 DB 참조를 기록한다. 실패 시 DB에 깨진 사진 참조를 남기지 않으며, 참조되지 않은 파일이 남을 수 있으나 자동 삭제하지 않는다.

## 2. 저비용 상시 운영 구성 비교

가격은 USD/월, 세금·환율·도메인·초과 트래픽·백업 작업 비용 제외. 실제 청구액과 메모리 사용량은 아직 측정하지 않았다.

| 구성 | 공식 가격 기준 / 계산 예 | 장점 | 고려할 점 |
|---|---|---|---|
| Railway Hobby + PostgreSQL + R2 | Hobby 최소 $5, 사용량 포함. RAM $10/GB·월, CPU $20/vCPU·월, 볼륨 $0.15/GB·월, egress $0.05/GB | 한 프로젝트에서 앱·DB 관리, 초기 운영이 간단함 | $5 고정 총액이 아님. 서버리스/절전 비활성화, 사용량 알림과 상한 설정 필요 |
| Render 유료 Web + PostgreSQL + R2 | 작은 512MB Web $7 + DB $6 = $13부터. 이미지 처리 여유를 둔 2GB Web $25 + DB $6 = $31부터 | 고정 컴퓨트 예산, 관리형 DB 복구·헬스체크 | 512MB의 대형 이미지 처리 안전성은 미검증. 예시 Blueprint는 2GB standard를 사용 |
| DigitalOcean 2GB VM + 자체 PostgreSQL + R2 | VM $12, 주간 시스템 백업 20%를 선택하면 $2.40 추가 | 앱·DB를 같은 VM에 배치해 낮은 고정비 구성 가능 | OS 패치·TLS·DB 업그레이드·백업을 직접 운영, 단일 장애 지점 |

공식 근거: [Railway 요금](https://docs.railway.com/pricing), [Render 요금](https://render.com/pricing), [Render 컴퓨트 사양](https://render.com/docs/compute-plans), [DigitalOcean VM](https://www.digitalocean.com/pricing/droplets), [DigitalOcean 백업](https://docs.digitalocean.com/products/backups/details/pricing/).

R2 Standard는 월 10GB 저장, Class A 100만 회, Class B 1,000만 회의 무료 구간이 있고 이후 저장은 $0.015/GB·월이다. R2 자체 인터넷 전송료는 무료지만 **앱을 거쳐 이미지가 전달되므로 호스팅 서비스 egress는 별도**다. [공식 R2 요금](https://developers.cloudflare.com/r2/pricing/)

**초기 권장안(설계 판단): Railway 유료 Hobby + 같은 지역 PostgreSQL + R2**, 앱 1개·worker 1개로 시작하고 운영 예산은 사용량을 측정해 확정한다. 예산 계획용으로 $15~25/월을 검토할 수 있지만 이 값은 측정된 청구액이 아니다. 고정 컴퓨트 예산과 관리형 DB 복구를 더 중시하면 Render 2GB 구성을 선택한다. 무료 Render는 15분 비활성 후 절전하므로 상시 즉시 접속 목표에 맞지 않는다. [무료 서비스 제한](https://render.com/docs/free)

## 3. 승인 후 배포 순서

1. 사용자에게 호스팅 사업자, 지역, 예상 월 비용, 예산 상한, DB/이미지 보관 정책을 제시해 승인받는다. 서비스 생성은 아직 실행하지 않았다.
2. 비공개 GitHub 저장소 권한을 필요한 저장소로 제한한다. 현재 feature 브랜치의 커밋을 검토한다. main 병합과 push도 별도 승인 대상이다.
3. PostgreSQL을 생성한다. 앱과 같은 리전·사설 네트워크를 우선 사용한다. 외부 접속이 필요하면 공급자 CA와 TLS 설정을 사용한다.
4. 공개 접근을 차단한 이미지 버킷과 **별도 백업 버킷**을 만든다. 앱 자격증명은 해당 버킷 범위로 제한한다. 버킷 공개 URL·정적 웹 호스팅을 켜지 않는다. 앱은 로그인된 요청에만 이미지를 중계한다.
5. 로컬에서 `python -m app.admin`을 실행해 긴 관리자 비밀번호의 Argon2id 해시를 생성한다. 평문 비밀번호를 저장소나 배포 로그에 남기지 않는다. 비밀번호 보관·회전은 사용자 관리다.
6. `.env.example`의 클라우드 변수를 호스팅 Secret에 입력한다. 필수: `ORBIT_MODE=cloud`, `ORBIT_STORAGE=s3`, `DATABASE_URL`, `ORBIT_PUBLIC_URL=https://...`, `ORBIT_ADMIN_USER`, `ORBIT_ADMIN_PASSWORD_HASH`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`. R2는 `S3_ENDPOINT_URL`, `S3_REGION=auto`도 지정한다.
7. `Dockerfile`로 빌드한다. 기본 cloud 모드는 설정이 빠지면 실행되지 않는다. 이미지에는 `.env`, 실제 DB·사진, 테스트 자료가 포함되지 않는다. 비root 계정으로 실행한다.
8. Render는 `render.yaml`을 검토 후 적용하며 auto deploy는 off다. Railway는 GitHub 연결 시 **자동 배포를 수동으로 끄고**, 승인된 커밋을 수동 배포한다. `railway.json` 자체는 자동 배포를 끄지 않는다. idle sleep/serverless는 끈다.
9. 공급자가 발급한 HTTPS 주소를 `ORBIT_PUBLIC_URL`로 맞춘다. 다른 Host는 차단된다. PC·휴대폰에서 로그인, 사진, 판매, 취소를 검증한다. `/healthz`는 최소 DB 상태만 공개한다.
10. 실제 원격 S3 권한, DB TLS, 도메인 TLS, 백업 예약 및 복구 훈련을 검증한 후 실사용을 시작한다. 이 단계들은 아직 실행하지 않았다.

## 4. SQLite → PostgreSQL 비파괴 이전

운영을 잠시 멈추고 신규 데이터 입력을 중지한다. 기존 `data/`와 `.env`는 그대로 보관한다. **동시에 로컬·클라우드 양쪽에서 판매를 입력하지 않는다.**

올바른 프로젝트에서 실행할 예:

```powershell
Set-Location 'C:\Users\USER\Documents\orbit-studio'
.\.venv\Scripts\python.exe -m app.operations export-sqlite --source 'C:\Users\USER\Documents\orbit-studio\data\orbit.db' --output 'C:\Users\USER\Documents\orbit-studio\backups\migration-20261126.zip'
.\.venv\Scripts\python.exe -m app.operations restore --source 'C:\Users\USER\Documents\orbit-studio\backups\migration-20261126.zip'
```

첫 명령은 SQLite를 `mode=ro`로 열어 무결성·외래 키·원본 SHA-256을 검사하고 portable ZIP을 만든다. 두 번째 명령은 **검증만** 수행한다. 원격에 연결하지 않는다. 이미 존재하는 출력 파일은 덮어쓰지 않는다.

승인 후 새 PostgreSQL과 새 빈 이미지 버킷을 대상으로 Secret을 구성하고, 서버가 중지된 유지보수 환경에서 같은 도구에 `--apply`를 명시한다. 기존 제품·판매 등이 있는 DB 또는 비어 있지 않은 S3 버킷에는 복원을 거부한다. 새 DB의 초기 기본 템플릿만 교체한다. 테이블 행·금액·ID를 재비교하고 PostgreSQL sequence를 갱신한 뒤 커밋한다. 실패 시 DB는 롤백한다. 업로드된 미참조 이미지가 남을 수 있지만 원본이나 이전 운영 DB는 삭제하지 않는다.

복원 후 상품 수, 판매 수, 재고 합계, 매출·비용·이익 합계, 이미지 해시를 원본과 비교한다. 테스트에서는 거래 비용 스냅샷, 이미지 바이트, 다음 생성 ID 및 취소 복원을 확인했다. 실제 사용자 데이터의 이전은 미실행이다.

## 5. 자동 백업과 장애 복구

`python -m app.operations backup --output <새 ZIP 경로>`는 DB 스냅샷과 이미지 및 해시 목록을 하나의 portable ZIP으로 만든다. PostgreSQL에서는 repeatable-read 스냅샷을 사용한다. 인증 세션은 백업하지 않으므로 복원 후 다시 로그인한다.

`--upload`는 `S3_BACKUP_BUCKET`의 `backups/` 경로로 올린다. 원본 이미지 버킷과 백업 버킷이 같으면 거부한다. `deploy/backup.sh`는 승인 후 공급자의 Cron에 연결할 수 있는 실행 스크립트다. **스케줄은 아직 생성하지 않았다.**

권장 운영 정책(목표이며 검증된 보장은 아님):

- 매일 03:00 KST (= 전날 18:00 UTC) 백업, 실패·24시간 이상 백업 미생성 시 알림.
- 백업 버킷 lifecycle로 일별 30일 보관; 월별 장기보관은 사용량·비용 확인 후 설정.
- 공급자 DB PITR/스냅샷도 활성화하고 복구 보존 기간을 확인. portable ZIP은 보완 수단.
- 주기적으로 신규 DB·신규 버킷에 복원 훈련. RPO 목표 24시간, RTO는 실제 훈련 후 측정.
- 이미지 손상은 백업 SHA 검사로 탐지. 배포 오류는 직전 검증 커밋으로 롤백. DB 마이그레이션은 추가형만 적용하며 앱 롤백과 데이터 복원을 구분.
- 저장소 다운로드 ZIP에는 실제 거래·사진이 포함된다. Git/공개 CI artifact로 올리지 않는다.

기존 UI의 전체 백업 ZIP은 로컬 SQLite용으로 유지했다. 신규 portable 복원 도구는 기존 UI ZIP과 다른 `database.json` 포맷이다. 구형 ZIP은 새 빈 로컬 폴더에 수동 복원 후 `export-sqlite`로 변환하며 운영 폴더를 덮어쓰지 않는다.

## 6. 검증 범위와 남은 제한

로컬 Windows에서 PostgreSQL 17 Docker 통합 테스트와 Chromium E2E를 실행했다. Linux Docker 이미지 빌드와 컨테이너 smoke 7건도 통과했다. 컨테이너는 cloud 모드로 PostgreSQL·로그인·접근 제어를 검증했으나 전송은 로컬 HTTP였으므로 실제 HTTPS 검증으로 계산하지 않는다. S3 저장·캐시 유실 복구·업로드 실패는 격리된 모의 저장소로 검증했다. MinIO 이미지 가져오기는 레지스트리 접근 실패로 실행하지 못했고, 실제 S3/R2 계정에는 접속하지 않았다.

앱은 단일 관리자용이며 MFA·사용자 초대·역할별 권한·계정 복구 메일은 없다. 로그인은 DB에 공유되는 5회 실패/5분 잠금과 12시간 세션을 사용한다. 관리자 해시를 변경하면 기존 세션이 무효화된다. 비밀번호 해시는 [OWASP Argon2id 권장 조건](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)을 검사한다.

대규모 이미지 작업 큐, 캐시 자동 정리, 다중 인스턴스 배포·무중단 스키마 변경, 고가용성, 실제 24시간 가동률·장애 복구 시간은 미검증이다. 현재 백업/복원은 10GiB 이하 아카이브 대상으로 제한하며 대규모 운영은 공급자 복구 도구를 사용한다. 로컬 개발 기본값은 계속 localhost + SQLite + 로컬 파일이다.
