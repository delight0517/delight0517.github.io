#!/usr/bin/env python3
"""Bounded public demand collection; private, atomic snapshots; no credentials."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

STATE = Path.home() / '.codex/workflow/appdev-demand'
LISTS = {
    'all': 'https://www.wishket.com/project/?text_search_type=all',
    'workflow': 'https://www.wishket.com/project/?d=A4MwvAjArANBBscDscAccCcMBMAGHEO2OAzDgCw6zaLZJA',
}
ANALYTICS = 'https://cloud-account-storage.imdisablebutgodisable.workers.dev/analytics/summary?appId=app-development&days=30'
AGENT = 'AppDevDemandMonitor/1.0'


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(source):
    p = Text()
    p.feed(source)
    return ' '.join(' '.join(p.parts).split())


def parse_projects(source):
    rows = {}
    for block in re.split(r'<div\s+class="project-info-box">', source)[1:]:
        section = block.split('</section>')[0]
        link = re.search(r'<a[^>]*href="(/project/(\d+)/)"[^>]*>(.*?)</a>', section, re.S)
        if not link:
            continue
        text = plain(section)
        date = re.search(r'등록일자\s*(\d{4}\.\d{2}\.\d{2})', text)
        status = 'closed' if '모집 마감' in text else 'open' if '모집 중' in text else 'unknown'
        kind = 'outsourcing' if '외주' in text else 'employment' if '기간제' in text else 'unknown'
        budget = re.search(r'(?:예상 금액|월 금액)\s*([\d,]+원|협의 후 결정)', text)
        region = re.search(r'((?:서울특별시|인천광역시|부산광역시|대구광역시|대전광역시|광주광역시|울산광역시|세종특별자치시|경기도|충청남도|충청북도|전라남도|전라북도|강원특별자치도|경상남도|경상북도|제주특별자치도)[^·]*?)\s*·', text)
        title = plain(link.group(3))
        rows[link.group(2)] = {
            'id': link.group(2), 'url': 'https://www.wishket.com' + link.group(1),
            'title': title, 'status': status, 'kind': kind,
            'registered': date.group(1).replace('.', '-') if date else None,
            'budgetDisplay': budget.group(1) if budget else None,
            'clientRegion': region.group(1).strip() if region else None,
            'restrictedDetails': '프라이빗 매칭' in text,
            'topicMatch': any(w in title for w in ['앱', '자동화', '업무', '워크스페이스', '연동', '주문', 'AI']),
        }
    if not rows:
        raise ValueError('No project cards parsed; layout or access may have changed. Not zero demand.')
    return list(rows.values())


def fetch(url):
    with urlopen(Request(url, headers={'User-Agent': AGENT}), timeout=20) as r:
        return r.read(3_000_001).decode('utf-8')


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    temp.write_text(value, encoding='utf-8')
    os.replace(temp, path)


def json_write(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def load_gsc(path):
    if path is None:
        return {'status': 'unknown', 'reason': 'Fresh Search Console connector receipts not supplied'}
    envelope = json.loads(path.read_text())
    observed = datetime.fromisoformat(envelope['checkedAt'])
    if observed.tzinfo is None or abs((datetime.now(timezone.utc) - observed).total_seconds()) > 86400:
        raise ValueError('GSC receipt timestamp is missing timezone or older than 24 hours')
    for name, receipt in envelope['reports'].items():
        if receipt.get('status') == 'blocked':
            continue
        if not all(k in receipt for k in ['siteUrl', 'startDate', 'endDate', 'rows']):
            raise ValueError('Incomplete GSC receipt: ' + name)
    return {'status': 'ok', **envelope}


def metric(gsc, key, field):
    receipt = gsc.get('reports', {}).get(key, {})
    # No rows means unavailable, never fabricate a measured zero.
    if receipt.get('status') == 'blocked' or not receipt.get('rows'):
        return None
    return receipt['rows'][0].get(field)


def changes(previous, projects, successfully_read):
    old = {p['id']: p for p in previous.get('projects', [])}
    new = [p['id'] for p in projects if p['id'] not in old] if previous else []
    status = [{'id': p['id'], 'before': old[p['id']]['status'], 'after': p['status']}
              for p in projects if p['id'] in old and p['status'] != old[p['id']]['status']]
    # Disappearance is not proof of closure. Only explicit observed status counts.
    return {'firstSeenIds': new, 'statusChanges': status, 'baseline': not bool(previous),
            'observedLists': successfully_read}


def render(snapshot):
    g = snapshot['gsc']
    checked = datetime.fromisoformat(snapshot['checkedAt']).astimezone(ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d %H:%M KST')
    lines = ['# 앱개발 수요와 유입 점검', '', checked, '',
             '공개 목록 표본과 실측 데이터를 구분한 보고입니다. 공고 수는 고객 수나 전체 시장 수요가 아닙니다.', '',
             '## 검색과 사이트 반응', '',
             '| 대상 | 최근 완결 7일 노출 | 클릭 | 이전 7일 노출 | 클릭 |',
             '| --- | ---: | ---: | ---: | ---: |']
    for label, key in [('사이트 전체', 'site'), ('앱 제작 안내', 'landing')]:
        vals = [metric(g, key + suffix, field) for suffix in ['_current', '_previous'] for field in ['impressions', 'clicks']]
        lines.append('| ' + label + ' | ' + ' | '.join('미확인' if v is None else str(v) for v in vals) + ' |')
    for name in ['site_current', 'site_previous']:
        r = g.get('reports', {}).get(name, {})
        if r.get('startDate'):
            label = '최근 완결 7일' if name == 'site_current' else '이전 7일'
            lines += ['', f"{label}: {r['startDate']} ~ {r['endDate']} (Google 보고 날짜 기준)"]
    countries = g.get('reports', {}).get('country_current', {}).get('rows', [])
    lines += ['', '최근 사이트 전체 검색 국가: ' + (', '.join(f"{r['keys'][0]} 노출 {r['impressions']} / 클릭 {r['clicks']}" for r in countries) or '미확인'),
              '이 국가는 사이트 전체 검색 사용자의 국가이며 앱 제작 구매자나 시군구 방문자의 지역이 아닙니다.']
    a = snapshot['analytics']
    if a.get('status') == 'ok':
        lines += ['', f"최근 30일 동의형 조회 {a['pageViews']} / 브라우저 {a['uniqueVisitors']} / 이벤트 {a['totalEvents']}",
                  '동의형 조회 국가: ' + json.dumps(a.get('pageViewCountries', {}), ensure_ascii=False),
                  '동의형 조회 광역 지역: ' + json.dumps(a.get('pageViewRegions', {}), ensure_ascii=False),
                  '유입 경로: ' + json.dumps(a.get('sources', {}), ensure_ascii=False),
                  '문의 이벤트: ' + json.dumps(a.get('events', {}), ensure_ascii=False)]
    else:
        lines += ['', '사이트 방문 분석: 미확인 (' + a.get('reason', 'fetch failure') + ')']
    lines += ['', '실제 수신 문의·상담·견적·계약·결제·앱 설치·활성 이용: 별도 수신/운영 증거 미연결. 클릭으로 대신 세지 않습니다.', '',
              '## 공개 의뢰 표본', '',
              f"ID 중복 제거 {len(snapshot['projects'])}개. 모집 중 외주 {sum(p['status']=='open' and p['kind']=='outsourcing' for p in snapshot['projects'])}개.",
              f"처음 관찰한 ID: {', '.join(snapshot['changes']['firstSeenIds']) or '없음 또는 최초 기준선'}.",
              '처음 관찰한 ID는 오늘 등록된 새 고객을 뜻하지 않습니다.', '',
              '| 요청 | 상태 | 형태 | 등록일 | 의뢰인 지역 | 예상 예산 |',
              '| --- | --- | --- | --- | --- | --- |']
    inbox = g.get('inbox', {})
    if inbox.get('status') == 'ok':
        index = lines.index('## 공개 의뢰 표본')
        lines[index:index] = [f"Gmail 관련 제목 검색 후보 {inbox.get('candidateCount', '미확인')}건. 제목 검색에 걸리지 않는 문의와 카카오 수신은 미확인입니다.", '']
    for p in snapshot['projects']:
        title = p['title'].replace('|', '\\|').replace('[', '').replace(']', '')
        lines.append(f"| [{title}]({p['url']}) | {p['status']} | {p['kind']} | {p['registered'] or '미확인'} | {p['clientRegion'] or '미확인'} | {p['budgetDisplay'] or '미확인'} |")
    lines += ['', '## 다음 행동', '']
    impressions = metric(g, 'landing_current', 'impressions')
    clicks = metric(g, 'landing_current', 'clicks')
    if impressions is not None and impressions < 30:
        lines += ['앱 제작 검색 노출이 적습니다. 관련 사례와 허용된 고객 채널 노출 실험을 우선합니다. 가격이나 전환율을 판정할 표본이 부족합니다.']
    elif clicks is not None and clicks == 0:
        lines += ['노출은 있으나 검색 클릭이 없습니다. 실제 검색어와 제목·설명의 적합성을 확인합니다. 인과관계는 미확정입니다.']
    else:
        lines += ['검색·방문·문의 단계의 확인된 변화를 보고 다음 실험 하나를 선택합니다. 측정이 비어 있으면 실패율을 계산하지 않습니다.']
    lines += ['', '관찰 범위: 각 목록 첫 페이지만. 비공개 상세·연락처는 수집하지 않습니다. 지원자와 댓글은 구매 수요로 세지 않습니다.', '', '## 수집 상태', '']
    for name, value in snapshot['sources'].items():
        lines.append(f"- {name}: {value['status']}" + (' — ' + value['reason'] if value.get('reason') else ''))
    lines += ['', '실패한 수집은 0건으로 대체하지 않습니다. 목록에서 사라진 항목은 마감으로 간주하지 않습니다.']
    return '\n'.join(lines) + '\n'


def collect(state, gsc_path=None):
    os.umask(0o077)
    state.mkdir(parents=True, exist_ok=True)
    os.chmod(state, 0o700)
    with (state / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        started = datetime.now(timezone.utc)
        previous = json.loads((state / 'latest.json').read_text()) if (state / 'latest.json').exists() else {}
        gates = json.loads((state / 'gates.json').read_text()) if (state / 'gates.json').exists() else {}
        snapshot = {'checkedAt': started.isoformat(), 'sources': {}, 'projects': [], 'gsc': {'status': 'unknown'}, 'analytics': {'status': 'unknown'}}
        rows = {}
        read = []
        try:
            if gates.get('wishket'):
                raise ValueError('Awaiting explicit user Resume; source not probed')
            robot = RobotFileParser()
            robot.parse(fetch('https://www.wishket.com/robots.txt').splitlines())
            delay = max(5, robot.crawl_delay('*') or 0)
            for name, url in LISTS.items():
                time.sleep(delay)
                try:
                    if not robot.can_fetch(AGENT, url):
                        raise ValueError('robots.txt disallows source')
                    html = fetch(url)
                    found = parse_projects(html)
                    snapshot['sources'][name] = {'status': 'ok', 'url': url, 'count': len(found), 'sha256': hashlib.sha256(html.encode()).hexdigest()}
                    read.append(name)
                    for p in found:
                        if p['id'] in rows and p['status'] != rows[p['id']]['status']:
                            p['status'] = 'unknown'  # simultaneous inconsistent listings
                        rows[p['id']] = p
                except Exception as e:
                    snapshot['sources'][name] = {'status': 'failed', 'reason': type(e).__name__ + ': ' + str(e)[:160], 'url': url}
        except Exception as e:
            snapshot['sources']['wishket'] = {'status': 'blocked' if gates.get('wishket') else 'failed', 'reason': str(e)[:160]}
        snapshot['projects'] = list(rows.values())
        inventory = {p['id']: p for p in previous.get('inventory', previous.get('projects', []))}
        snapshot['changes'] = changes({'projects': list(inventory.values())} if previous else {}, snapshot['projects'], read)
        inventory.update(rows)
        snapshot['inventory'] = list(inventory.values())
        try:
            if gates.get('analytics'):
                raise ValueError('Awaiting explicit user Resume; source not probed')
            a = json.loads(fetch(ANALYTICS))
            if a.get('appId') != 'app-development' or not all(isinstance(a.get(k), (int, float)) for k in ['pageViews', 'uniqueVisitors', 'totalEvents']):
                raise ValueError('Unexpected analytics schema')
            snapshot['analytics'] = {'status': 'ok', **{k: a.get(k) for k in ['days', 'pageViews', 'uniqueVisitors', 'totalEvents', 'events', 'sources', 'pageViewCountries', 'pageViewRegions', 'developerStats']}}
        except Exception as e:
            snapshot['analytics'] = {'status': 'failed', 'reason': str(e)[:160]}
        try:
            snapshot['gsc'] = load_gsc(gsc_path)
        except Exception as e:
            snapshot['gsc'] = {'status': 'failed', 'reason': str(e)[:160]}
        signal = {
            'openTopicIds': sorted(p['id'] for p in snapshot['projects'] if p['status'] == 'open' and p['kind'] == 'outsourcing' and p['topicMatch'] and not p['restrictedDetails']),
            'landingClicks': metric(snapshot['gsc'], 'landing_current', 'clicks'),
            'siteClicks': metric(snapshot['gsc'], 'site_current', 'clicks'),
            'contactClicks': (snapshot['analytics'].get('events') or {}).get('contact:channel-click'),
            'inboxCandidateCount': snapshot['gsc'].get('inbox', {}).get('candidateCount'),
            'sourceStatuses': {k: v['status'] for k, v in snapshot['sources'].items()},
            'analyticsStatus': snapshot['analytics']['status'], 'gscStatus': snapshot['gsc']['status'],
        }
        snapshot['signal'] = signal
        snapshot['notify'] = signal != previous.get('signal')
        stamp = started.strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
        json_write(state / 'runs' / (stamp + '.json'), snapshot)
        json_write(state / 'latest.json', snapshot)
        atomic(state / 'latest.md', render(snapshot))
        with (state / 'runs.jsonl').open('a') as stream:
            stream.write(json.dumps({'run': stamp, 'checkedAt': snapshot['checkedAt'], 'publicSample': len(rows), 'gsc': snapshot['gsc']['status'], 'analytics': snapshot['analytics']['status']}) + '\n')
        return snapshot


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state-dir', type=Path, default=STATE)
    p.add_argument('--gsc-input', type=Path)
    args = p.parse_args()
    result = collect(args.state_dir, args.gsc_input)
    print(json.dumps({'report': str(args.state_dir / 'latest.md'), 'sample': len(result['projects']), 'sources': result['sources'], 'gsc': result['gsc']['status'], 'analytics': result['analytics']['status'], 'changes': result['changes'], 'notify': result['notify']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
