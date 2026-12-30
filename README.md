# 주식 브리핑

미국 주식 시장의 돈이 어느 섹터로 흐르는지 한 시간마다 보여주는 개인용 웹앱이에요.

- **홈**: 11개 섹터의 자금 흐름
- **섹터**: 하루 동안의 흐름과 대표 종목 4개
- **종목**: 평균 목표주가, 예상 주가 범위, 매수·보유·매도 의견, 뉴스(호재는 초록, 악재는 빨강)
- **아침 알림**: 한국 시간 06:40쯤 하루 한 번

GitHub가 매시 37분에 새 데이터를 받아 비밀번호로 잠근 뒤 웹페이지로 올려요. 서버도 비용도 없어요.

## 처음 한 번 할 일

> 키와 비밀번호는 아래 **Secrets**에만 저장하세요. 코드, 이슈, 채팅에 붙여넣지 마세요.

### 1. 무료 키 받기

| 저장할 이름 | 받는 곳 |
|---|---|
| `ALPACA_KEY_ID`, `ALPACA_SECRET_KEY` | [alpaca.markets](https://alpaca.markets) 가입 → **Paper Trading** 화면 → API Keys → Generate |
| `ALPHAVANTAGE_KEY` | [alphavantage.co/support](https://www.alphavantage.co/support/#api-key) |
| `FMP_KEY` (선택) | [financialmodelingprep.com](https://site.financialmodelingprep.com/developer/docs) 가입 → Dashboard. 있으면 일부 종목에 예상 주가 범위가 보여요 |

모의투자(Paper) 키만 쓰고 주문 기능은 없어요. 미성년자라면 가입 약관의 나이 조건을 먼저 확인하고 보호자와 함께 가입하세요.

직접 정하는 값도 두 개 있어요.

| 저장할 이름 | 정하는 법 |
|---|---|
| `SITE_PASSWORD` | 앱을 열 때 쓸 비밀번호, 10자 이상. 잠긴 파일은 누구나 내려받을 수 있으니 서로 관계없는 단어 네 개처럼 길게 정하세요 |
| `NTFY_TOPIC` | 알림 채널 이름. 이름을 알면 누구나 볼 수 있으니 `brief-` 뒤에 아무 글자와 숫자를 열 개쯤 붙여 정하세요 |

### 2. 저장소 설정

1. **Settings → Pages → Source**를 **GitHub Actions**로 골라요. 무료 계정은 저장소가 공개일 때만 웹페이지를 올릴 수 있어요.
2. **Settings → Secrets and variables → Actions → New repository secret**에 위 값을 하나씩 저장해요. `SITE_PASSWORD`를 저장하기 전에는 갱신이 시작되지 않아요.

### 3. 첫 실행

1. **Actions → 매시간 갱신 → Run workflow**를 눌러요. 처음에는 판정 모델(4.6GB)을 받느라 오래 걸려요.
2. 끝나면 실행 화면에 나오는 주소를 폰에서 열고 비밀번호를 넣어요.
3. 아이폰은 Safari의 공유 → **홈 화면에 추가**, 안드로이드는 Chrome 메뉴 → **홈 화면에 추가**를 눌러요.

### 4. 아침 알림

[ntfy](https://ntfy.sh) 앱을 설치하고 `NTFY_TOPIC`에 저장한 이름을 구독해요.

## 숫자 읽는 법

- **자금 흐름**은 실제 입출금이 아니라 추정치예요. S&P 500 종목의 15분봉마다 `거래대금 × 종가 위치`를 구해 섹터별로 더해요. 종가가 그 봉의 고가면 +1, 저가면 -1이에요(체이킨 머니플로우 방식).
- **시세**는 무료 데이터라 15분 넘게 늦어요. 미국 장이 쉬는 동안에는 마지막 장의 값이 보여요.
- **목표주가와 의견**은 무료 한도가 하루 25건이라 44종목이 이틀에 걸쳐 갱신돼요.
- **호재·악재**는 공개 모델 Gemma가 제목만 보고 골라요. 직접 분류한 한국어 제목 54개와는 87%, 영어 제목 56개와는 80% 일치했어요.
- **뉴스**는 언론사가 공개한 RSS에서 제목에 종목 이름이 있는 기사를 골라요. 한국어 기사가 5건보다 적은 종목은 영어 기사를 번역해 함께 보여줘요.

투자 권유가 아니고, 숫자가 틀리거나 늦을 수 있어요.

## 바꾸고 싶을 때

- **대표 종목**: `pipeline/config/us.json`. `include`는 한국어 제목에서, `include_en`은 영어 제목에서 찾을 이름이에요(정규식).
- **언론사**: `pipeline/config/feeds.json`
- **갱신 시각**: `.github/workflows/refresh.yml`의 `cron` (UTC 기준)
- **비밀번호**: `SITE_PASSWORD`를 새로 저장하면 다음 갱신부터 바뀌어요. 이전 데이터를 풀 수 없어서 뉴스와 목표주가는 처음부터 다시 쌓이고, `data` 브랜치의 지난 기록은 예전 비밀번호로만 열려요.
- **S&P 500 구성 종목**: `pipeline/config/sp500.json`. 2026-12-28 기준이라 편입·편출이 있으면 직접 고쳐야 해요.

## 문제가 생기면

- **마지막 갱신이 오래됐다고 나와요**: Actions에서 빨간 실행을 열어 보세요. 어느 출처가 실패했는지 위쪽에 적혀 있어요.
- **정해진 시각보다 늦어요**: GitHub가 바쁘면 예약 실행이 몇 분에서 몇십 분 늦어져요.
- **일부 뉴스가 '판정 전'이에요**: 한 번에 10분까지만 판정하고 나머지는 다음 갱신 때 이어서 해요.

## 컴퓨터에서 실행하기

```bash
pip install -r requirements.txt pytest
```

```bash
python -m pytest
```

키 없이 샘플 화면을 보려면:

```bash
SITE_PASSWORD=sample-password python -m pipeline.run --demo
```

```bash
python -m http.server --directory out/site
```

http://localhost:8000 을 열고 `sample-password`를 넣어요.

## 폴더

- `pipeline/`: 데이터를 받아 계산하고 잠그는 코드. `run.py`가 시작점이에요
- `site/`: 웹앱
- `data` 브랜치: 하루에 하나씩 쌓이는 잠긴 기록. 나중에 예측 기능을 만들 때 쓸 재료예요
