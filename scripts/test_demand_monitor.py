import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from demand_monitor import parse_projects, changes, metric, load_gsc
from demand_monitor import collect
from unittest.mock import patch
import json


def card(number, status='모집 중', kind='외주'):
    return f'<div class="project-info-box"><section><div>{status}</div><a href="/project/{number}/"><p>신청 앱 업무 연동</p></a><p>예상 금액 5,000,000원</p><div>{kind} 인천광역시 서구 · 등록일자 2026.09.30.</div></section></div>'


class DemandTests(unittest.TestCase):
    def test_dedupe_status_and_region(self):
        rows = parse_projects(card(12) + card(12) + card(13, '모집 마감', '기간제'))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['clientRegion'], '인천광역시 서구')
        self.assertEqual(rows[1]['status'], 'closed')
        self.assertEqual(rows[1]['kind'], 'employment')

    def test_access_failure_is_not_zero_demand(self):
        with self.assertRaises(ValueError):
            parse_projects('<html>로그인 또는 접근 거부</html>')

    def test_missing_rows_are_unknown_measured_zero_is_zero(self):
        self.assertIsNone(metric({'reports': {'x': {'rows': []}}}, 'x', 'clicks'))
        self.assertEqual(metric({'reports': {'x': {'rows': [{'clicks': 0}]}}}, 'x', 'clicks'), 0)

    def test_disappearance_does_not_close(self):
        previous = {'projects': [{'id': '12', 'status': 'open'}]}
        self.assertEqual(changes(previous, [], ['workflow'])['statusChanges'], [])
        self.assertEqual(changes(previous, [{'id': '12', 'status': 'closed'}], ['workflow'])['statusChanges'][0]['after'], 'closed')

    def test_stale_receipts_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'gsc.json'
            path.write_text(json.dumps({'checkedAt': (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(), 'reports': {}}))
            with self.assertRaises(ValueError):
                load_gsc(path)

    def test_failure_recovery_keeps_seen_inventory_and_private_output(self):
        def good(url):
            if url.endswith('robots.txt'):
                return 'User-agent: *\nAllow: /project/\nCrawl-delay: 5'
            if '/analytics/' in url:
                return json.dumps({'appId':'app-development','pageViews':0,'uniqueVisitors':0,'totalEvents':0})
            return card(12)
        with tempfile.TemporaryDirectory() as folder, patch('demand_monitor.time.sleep'), patch('demand_monitor.fetch', side_effect=good):
            state = Path(folder)
            first = collect(state)
            self.assertTrue(first['changes']['baseline'])
            self.assertEqual(len(first['inventory']), 1)
            with patch('demand_monitor.fetch', side_effect=OSError('network unavailable')):
                broken = collect(state)
                self.assertEqual(len(broken['inventory']), 1)
                self.assertEqual(broken['analytics']['status'], 'failed')
            recovered = collect(state)
            self.assertEqual(recovered['changes']['firstSeenIds'], [])
            unchanged = collect(state)
            self.assertFalse(unchanged['notify'])
            self.assertEqual((state / 'latest.json').stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
