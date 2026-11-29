import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from translation_hub import QuestReader, translate_zh_to_ja


class HubTests(unittest.TestCase):
    def test_new_quest_preserves_title_and_partial_record(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'log.jsonl'
            p.write_text(json.dumps({'text': '古い内容'}) + '\n', encoding='utf8')
            r = QuestReader(p)
            title = json.dumps({'text': '新しい依頼'}) + '\n'
            body = 'リスボンの交易所へ行ってください。\n必要な物を確認してください。\n依頼人に報告してください。'
            record = json.dumps({'text': body}) + '\n'
            with p.open('a', encoding='utf8') as f: f.write(title + record[:-5])
            self.assertEqual(r.poll(), [])
            with p.open('a', encoding='utf8') as f: f.write(record[-5:])
            self.assertEqual(r.poll(), [('任务标题', '新しい依頼'), ('任务正文', body)])
            self.assertEqual(r.poll(), [])

    def test_truncated_log_does_not_reuse_old_title(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'log.jsonl'
            p.write_text('x' * 300, encoding='utf8')
            r = QuestReader(p); r.previous = '古い依頼'
            p.write_text(json.dumps({'text': '新しい内容'}) + '\n', encoding='utf8')
            self.assertEqual(r.poll(), [])
            self.assertEqual(r.previous, '新しい内容')

    def test_translate_zh_to_ja_deepseek_and_usage(self):
        payload = json.dumps({
            'choices': [{'finish_reason': 'stop', 'message': {'content': 'おはようございます！よろしくお願いします。'}}],
            'usage': {'prompt_tokens': 40, 'completion_tokens': 15, 'prompt_cache_hit_tokens': 10},
        }).encode('utf-8')
        usages = []
        class FakeResp(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *args): return False
        with patch('translation_hub.urllib.request.urlopen', return_value=FakeResp(payload)) as mock_open:
            ja = translate_zh_to_ja('早上好，请多关照', key='sk-test', provider='deepseek', on_usage=usages.append)
        self.assertEqual(ja, 'おはようございます！よろしくお願いします。')
        self.assertEqual(len(usages), 1)
        self.assertEqual(usages[0]['completion_tokens'], 15)
        req = mock_open.call_args[0][0]
        body = json.loads(req.data.decode('utf-8'))
        self.assertEqual(body['model'], 'deepseek-flash')
        self.assertEqual(body['thinking'], {'type': 'disabled'})

    def test_translate_zh_to_ja_local_and_empty_validation(self):
        with self.assertRaises(ValueError):
            translate_zh_to_ja('   ', key='sk-test')
        payload = json.dumps({
            'done': True,
            'done_reason': 'stop',
            'message': {'content': 'おはよう！'},
        }).encode('utf-8')
        class FakeResp(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *args): return False
        with patch('translation_hub.urllib.request.urlopen', return_value=FakeResp(payload)):
            ja = translate_zh_to_ja('早上好', provider='local-fast', tone='轻松口语（好友/公会）')
        self.assertEqual(ja, 'おはよう！')
