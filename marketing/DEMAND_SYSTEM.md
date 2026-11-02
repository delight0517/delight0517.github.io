# 앱개발 수요와 유입 점검 시스템

2026년 10월 3일 구축. 기존 도구로 공개 의뢰, Google 검색, 동의형 방문, 문의 관련 Gmail 검색 후보를 비교한다. 수집기는 Python 표준 라이브러리만 사용한다. 추가 유료 구독과 API 키 설치가 필요하지 않다. Codex 정기 실행은 계정 사용량을 사용할 수 있다.

## 수집과 보관

- 수집기: `scripts/demand_monitor.py`
- 공개 수요: 위시켓 전체 목록과 기존에 확인한 업무 시스템 목록 각각 첫 페이지. 프로젝트 ID로 중복 제거. 등록일·최신 모집 상태·예상 예산·의뢰인 지역·외주/기간제를 구분한다. 유사 제목의 재등록과 한 고객의 복수 공고는 고유 고객 수로 계산하지 않는다.
- robots.txt를 매 실행 확인하고 최소 5초 간격으로 두 목록만 읽는다. 비공개 상세·연락처·첨부 파일은 수집하지 않는다. 빈 HTML/파서 실패는 0건이 아니라 실패다.
- GSC Wizard: 확인된 `https://delight0517.github.io/` 소유 속성의 최신 완결 7일과 이전 7일을 비교한다. 앱 제작 URL은 `https://delight0517.github.io/app-development.html`로 필터한다. 사이트 전체 국가와 앱 제작 검색어를 따로 읽는다.
- 기존 공개 동의형 분석: app-development 최근 30일 조회·브라우저·출처·국가·광역 지역·문의 이벤트. 동의하지 않은 방문과 앱 설치/활성 이용을 나타내지 않는다.
- Gmail: 10월 3일 연결 계정이 문의 이메일 `rogan2534@gmail.com`과 일치함을 프로필로 확인했다. 관련 제목 후보만 검색한다. 개인정보와 원문을 공개 저장소에 저장하지 않는다. 후보를 실제 문의로 확정하려면 사람이 보낸 앱개발 의뢰인지 내용 확인이 필요하다. 카카오 수신은 현재 미연결이다.
- 결과는 `/Users/rogan/.codex/workflow/appdev-demand/`에 비공개로 저장한다. 디렉터리 700, 생성 파일 600. `latest.md`, `latest.json`, 날짜별 `runs/*.json`, 실행 이력 `runs.jsonl`이 있다. 소스 저장소에 운영 고객 정보를 쓰지 않는다.

## 매일 실행 절차

현재 채팅의 예약 점검은 매일 오전 10시 KST다. Mac과 Codex 앱이 실행 중이어야 로컬 작업을 할 수 있다. 잠든 Mac을 깨우거나 Windows에 접속하지 않는다.

1. 최신 appDev AGENTS와 `workflow-control context`를 적용한다. `/Users/rogan/.codex/workflow/appdev-demand/gates.json`이 있으면 먼저 읽는다. 사용자 조치 대기 중인 서비스는 재조회하지 않는다. 자동 인증 폴링과 automation-7 재활성화는 금지다.
2. GSC 연결 속성 접근이 유효할 때 최신 완결일을 API metadata에서 확인한다. 해당 날까지 7일과 그 이전 7일로 아래 6개 보고서를 조회한다. 새롭게 반환된 완결일을 사용하고 2026년 9월 날짜를 고정 재사용하지 않는다.
3. Gmail 연결 계정이 기존 문의 계정과 일치할 때 검색한다. 계정이 다르거나 인증 실패이면 후보 수를 미확인으로 두고 해당 수집을 gate로 중지한다. 로그인 계정 선택 전 account-book을 확인한다. 새 계정 생성과 사용자 대신 자격 증명 입력은 하지 않는다.
4. 새 API 응답을 비밀정보 없는 구조로 `gsc-input.json`에 저장한다. checkedAt은 이번 실행의 timezone 있는 ISO 날짜다. 24시간 넘은 응답은 수집기가 거부한다.
5. 아래 명령을 한 번 실행하고 종료 결과를 확인한다. 타임아웃이면 기존 프로세스 상태를 확인하며 같은 실행을 중복 시작하지 않는다.

```sh
python3 /Users/rogan/appDev/delight0517.github.io/scripts/demand_monitor.py --gsc-input /Users/rogan/.codex/workflow/appdev-demand/gsc-input.json
```

6. `latest.md`와 JSON을 읽고 실제 수집 성공/실패, 새로 관찰한 적합 외주, 모집 변경, 클릭·문의 이벤트·메일 후보 변화와 다음 조치 하나를 확인한다. 파서 변화나 누락은 실패로 기록한다. `notify=false`이고 새 의미 있는 내용이 없으면 사용자에게 반복 상태 보고를 하지 않는다. `notify=true`도 중요한 변화인지 먼저 검토한다.
7. 관련 실제 의뢰의 조건과 사용자 구현 경험을 대조해 사례 링크와 제안 초안을 준비한다. 현재 시스템의 책임은 조사·비교·보고·제안 준비다. 다른 채팅의 판매 자동화에 메시지하거나 중복 연락하지 않는다. 외부 발송·지원·유료 집행은 별도 정확한 대상과 범위의 승인에 따른다.

## GSC 입력 규약

`reports` 안에 다음 이름으로 각 `structuredContent` 응답을 저장한다. 실패 응답은 status=blocked와 간단한 reason으로 저장하고 숫자 0을 만들지 않는다.

| 이름 | 기간 | 차원과 필터 |
| --- | --- | --- |
| site_current | 최근 완결 7일 | 차원 없음, 속성 전체 |
| site_previous | 이전 7일 | 차원 없음, 속성 전체 |
| landing_current | 최근 완결 7일 | page equals 앱 제작 URL |
| landing_previous | 이전 7일 | page equals 앱 제작 URL |
| country_current | 최근 완결 7일 | country, 속성 전체 |
| query_current | 최근 완결 7일 | query, page equals 앱 제작 URL |

입력 최상위 형식은 checkedAt, reports, inbox다. inbox에는 status, candidateCount, query, truncated, confirmedInquiryCount를 쓴다. 수신 원문·연락처·토큰은 저장하지 않는다. `confirmedInquiryCount`는 확인하지 않았으면 null이다. 검색 후보와 확정 문의는 다르다.

Gmail 검색 조건:

```text
to:rogan2534@gmail.com -from:rogan2534@gmail.com -in:spam -in:trash -category:promotions newer_than:30d {subject:"앱 제작 문의" subject:"앱 개발 문의" subject:"앱 외주" subject:"アプリ制作"}
```

검색 상한 50개. 다음 페이지가 있으면 후보 수를 전체 건수로 주장하지 않고 truncated=true로 표시한다. 제목 밖 문의는 이 측정에서 누락될 수 있다.

## 사용자 조치와 알림

인증·OS 권한 등 실제 인간 조치가 필요하면 independent 수집을 먼저 끝낸다. gates.json에 해당 서비스 키와 관찰된 원인·체크포인트를 기록하고 기존 동일 알림을 재사용한다. 최초 한 번만 appDev 지침의 GPT 알림을 주고 ‘완료 후 알리미의 Resume을 누르거나 원래 채팅에 재개라고 보내 주세요.’라고 안내한다. 이후 해당 서비스 조회를 하지 않는다. 명시적 Resume 때 해당 서비스만 한 번 재확인하고 성공한 gate만 지운다.

gates.json에서 수집기가 인식하는 키는 wishket, analytics다. GSC와 Gmail gate는 예약 실행 담당자가 커넥터 호출 전에 적용한다. 차단되지 않은 공개 수집은 계속할 수 있다. 사람의 조치를 기다리는 반복 검사로 바꾸지 않는다.

## 검증

`python3 -m unittest discover -s scripts -p test_demand_monitor.py`로 중복 ID·상태·지역 파싱, 실패를 0으로 오인하지 않음, 미확인과 실제 0 구분, 사라진 항목의 잘못된 마감 방지, 오래된 GSC 응답 거부, 수집 실패 후 회복·관찰 이력 유지·알림 중복 억제·비공개 파일 권한을 확인한다.

이 시스템의 목표는 실제 수요와 도달을 보고 다음 실험을 바꾸는 것이다. 조회·클릭·후보·초안·예약 실행은 상담·수주·결제 증거가 아니다.
