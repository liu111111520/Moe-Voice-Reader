from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from PySide6.QtCore import QByteArray, QEventLoop, QObject, QTimer, Signal
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QApplication

from reader_app.config import ConfigStore, MODEL, VOICE, ReaderError, default_home, key_storage_label, protect
from reader_app.win32 import SingleInstance
from reader_app.text import Message, build_segments, clean_text, document_id, load_conversation, parse_conversation, split_text, validate_text, reading_sentences
from reader_app.storage import Library, audio_key
from reader_app.audio import inspect_mp3
from reader_app.dubbing import format_srt, generate_silence_mp3, merge_mp3_segments, strip_mp3_tags
from reader_app.network import API, PRICE_URL, FishClient, zero_price_row
from reader_app.buffering import BufferPolicy

APP = QApplication.instance() or QApplication([])
MP3 = (bytes.fromhex('fffb9000') + bytes(413)) * 3
PRICE = f'| `{MODEL}` | \\$0.00 / M UTF-8 bytes |'


def spin(milliseconds=250):
    loop = QEventLoop(); QTimer.singleShot(milliseconds, loop.quit); loop.exec()


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='desktop-reader-')
        self.home = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.cfg = ConfigStore(self.home)

    def test_dpapi_roundtrip_and_file_contains_no_plaintext_key(self):
        key = 'test-key-never-uploaded'
        if os.name == 'nt':
            self.assertEqual(protect(protect(key.encode()), decrypt=True).decode(), key)
        else:
            with self.assertRaises(ReaderError):
                protect(key.encode())
        self.cfg.set_key(key); self.cfg.save()
        self.assertNotIn(key, self.cfg.path.read_text(encoding='utf-8'))
        self.assertEqual(ConfigStore(self.home).get_key(), key)
        if os.name != 'nt' and self.cfg.settings.key_cipher.startswith('file:restricted:'):
            self.assertEqual(stat.S_IMODE(self.cfg.key_file.stat().st_mode), 0o600)
        self.cfg.clear_key(); self.cfg.save()
        with self.assertRaises(ReaderError):
            ConfigStore(self.home).get_key()
        self.assertFalse(self.cfg.key_file.exists())

    def test_default_home_per_platform_and_posix_single_instance(self):
        fake_home = Path('/tmp/userhome')
        self.assertEqual(default_home('win32', {'LOCALAPPDATA': r'C:\Data'}, fake_home), Path(r'C:\Data') / 'FishVoiceReader')
        self.assertEqual(default_home('darwin', {}, fake_home), fake_home / 'Library' / 'Application Support' / 'FishVoiceReader')
        self.assertEqual(default_home('linux', {}, fake_home), fake_home / '.local' / 'share' / 'FishVoiceReader')
        self.assertEqual(default_home('linux', {'XDG_DATA_HOME': '/tmp/xdg'}, fake_home), Path('/tmp/xdg') / 'FishVoiceReader')
        self.assertTrue(key_storage_label())
        if os.name != 'nt':
            server = f'MoeVoiceReader.Test.{os.getpid()}.{time.monotonic_ns()}'
            woke = []
            first = SingleInstance(server_name=server)
            self.addCleanup(first.close)
            self.assertFalse(first.already_running)
            first.listen(lambda: woke.append(True))
            second = SingleInstance(server_name=server)
            self.addCleanup(second.close)
            self.assertTrue(second.already_running)
            SingleInstance.show_existing(server_name=server)
            end = time.monotonic() + 1.5
            while not woke and time.monotonic() < end:
                spin(20)
            self.assertTrue(woke)

    def test_legacy_model_migration_preserves_credentials_and_voice(self):
        self.cfg.set_key("legacy-test-key")
        self.cfg.settings.voice_id = "a" * 32
        self.cfg.save()
        stored = json.loads(self.cfg.path.read_text(encoding="utf-8"))
        stored["model"] = "s2.1-pro-free"
        self.cfg.path.write_text(json.dumps(stored), encoding="utf-8")
        migrated = ConfigStore(self.home)
        migrated.validate_disk_model()
        self.assertEqual(migrated.get_key(), "legacy-test-key")
        self.assertEqual(migrated.settings.voice_id, "a" * 32)

    def test_model_guard_rejects_disk_tamper(self):
        self.cfg.save()
        for value in ['s2.1-pro','drama-3','s2-pro','s2.1-pro-free-typo','']:
            self.cfg.settings.model = value
            with self.assertRaises(ReaderError): self.cfg.validate()
        self.cfg.settings.model = MODEL
        self.cfg.validate_disk_model()
        self.cfg.path.write_text('{"model":"drama-3"}',encoding='utf-8')
        with self.assertRaises(ReaderError): self.cfg.validate_disk_model()

    def test_bad_disk_config_can_be_repaired_by_saving(self):
        for malformed in ('[]', 'null', '"text"', '{bad'):
            self.cfg.path.write_text(malformed, encoding='utf-8')
            with self.assertRaisesRegex(ReaderError, '重新保存'):
                self.cfg.validate_disk_model()
            self.assertTrue(ConfigStore(self.home).load_error)
            self.cfg.save()
            self.cfg.validate_disk_model()

    def test_extended_speed_and_cleanup_settings_roundtrip(self):
        for speed in (.5,.8,1.,1.5):
            self.cfg.settings.speed=speed; self.cfg.validate()
        for speed in (.49,1.51,float('nan')):
            self.cfg.settings.speed=speed
            with self.assertRaises(ReaderError): self.cfg.validate()
        self.cfg.settings.speed=.5
        self.cfg.settings.clear_cache_on_start_and_exit=False
        self.cfg.save(); restored=ConfigStore(self.home)
        self.assertEqual(restored.settings.speed,.5)
        self.assertFalse(restored.settings.clear_cache_on_start_and_exit)

    def test_legacy_cleanup_preferences_migrate_to_one_switch(self):
        for startup, shutdown in ((False, False), (False, True), (True, False), (True, True)):
            self.cfg.path.write_text(json.dumps({'clear_cache_on_start': startup, 'clear_cache_on_exit': shutdown}))
            restored = ConfigStore(self.home)
            self.assertEqual(restored.settings.clear_cache_on_start_and_exit, startup or shutdown)
            restored.save()
            saved = json.loads(restored.path.read_text(encoding='utf-8'))
            self.assertNotIn('clear_cache_on_start', saved)
            self.assertNotIn('clear_cache_on_exit', saved)

    def test_buffer_target_adapts_and_stays_bounded(self):
        policy=BufferPolicy(); self.assertEqual(policy.target,30)
        policy.delivered(22); self.assertEqual(policy.target,54)
        self.assertEqual(policy.low_water,38)
        policy.wants_more(55)
        self.assertTrue(policy.wants_more(37))
        policy.stalled(); self.assertEqual(policy.target,60)
        for _ in range(8): policy.delivered(1)
        self.assertEqual(policy.target,40)

    def test_buffer_refill_uses_hysteresis(self):
        policy=BufferPolicy()
        self.assertTrue(policy.wants_more(20))
        self.assertFalse(policy.wants_more(31))
        self.assertFalse(policy.wants_more(20))
        self.assertTrue(policy.wants_more(14))

    def test_volume_and_integer_sentence_gap_persist_and_reject_invalid_config(self):
        self.cfg.settings.volume=37; self.cfg.settings.sentence_gap_seconds=1.5; self.cfg.save()
        restored=ConfigStore(self.home)
        self.assertEqual((restored.settings.volume,restored.settings.sentence_gap_seconds),(37,1.5))
        for value in (-1,61,.25,True,float('nan')):
            self.cfg.settings.sentence_gap_seconds=value
            with self.assertRaises(ReaderError): self.cfg.validate()
        self.cfg.settings.sentence_gap_seconds=1
        for value in (-1,101,False):
            self.cfg.settings.volume=value
            with self.assertRaises(ReaderError): self.cfg.validate()

    def test_exact_sentence_units_and_long_sentence_limits(self):
        text='你好呀！“这是第二句。”第三句？\nDr. Wang explains this. Next sentence.'
        sentences=reading_sentences(text)
        self.assertEqual(sentences,['你好呀！','“这是第二句。”','第三句？','Dr. Wang explains this.','Next sentence.'])
        segments=build_segments([Message('assistant',text)])
        self.assertEqual([s.text for s in segments],sentences)
        self.assertTrue(all(len(s.text)<=220 for s in build_segments([Message('assistant','很长的文字，'*500+'。')])) )

    def test_plaintext_legacy_key_migrates_encrypted_only_for_free_model(self):
        (self.home/'.env').write_text('FISH_API_KEY=legacy-local-test\nFISH_MODEL='+MODEL,encoding='utf-8')
        migrated = ConfigStore(self.home)
        self.assertEqual(migrated.get_key(),'legacy-local-test')
        self.assertNotIn('legacy-local-test',migrated.path.read_text())

    def test_markdown_code_math_cleanup(self):
        text = clean_text('# 标题\n- **你好** [论文](https://example.com)\n```python\nprint(secret)\n```\n$$x^2$$\n\\(y\\)')
        self.assertNotIn('secret',text); self.assertIn('略过代码块',text); self.assertIn('数学公式',text); self.assertIn('标题',text); self.assertIn('论文',text)
        self.assertNotIn('https://',text)
        self.assertIn('略过代码块',clean_text('```python\nnever_read_this'))

    def test_long_unicode_segmentation_preserves_text(self):
        text = '这是一段研究 Transformer😀，句子需要依次读完。'*500
        result = split_text(text)
        self.assertGreater(len(result),50)
        self.assertLessEqual(len(result[0]),100)
        self.assertTrue(all(0<len(chunk)<=220 for chunk in result))
        self.assertEqual(''.join(result),text)

    def test_role_parsing_both_modes_and_code_fences(self):
        raw = '# User\n你好\n# ChatGPT\n第一条回答。\n```txt\nUser: not_a_message\n```\n**用户：** 第二个问题\n## Assistant\n第二条回答。'
        messages, warning = parse_conversation(raw)
        self.assertFalse(warning)
        self.assertEqual([m.role for m in messages],['user','assistant','user','assistant'])
        assistant = build_segments(messages)
        self.assertTrue(all(s.role=='assistant' for s in assistant))
        self.assertEqual(set(s.message_index for s in assistant),{1,3})
        both = build_segments(messages,True)
        self.assertEqual(set(s.message_index for s in both),{0,1,2,3})
        self.assertTrue(both[0].text.startswith('用户说'))
        self.assertNotEqual(document_id(messages,False,VOICE),document_id(messages,True,VOICE))

    def test_unlabelled_and_encodings(self):
        messages, warning = parse_conversation('这是普通回答。')
        self.assertTrue(warning); self.assertEqual(messages,[Message('assistant','这是普通回答。')])
        for encoding in ['utf-8-sig','utf-16','gb18030']:
            file = self.home/'dialog.md'; file.write_bytes('用户：你好\nChatGPT：回答'.encode(encoding))
            self.assertEqual(len(load_conversation(file)[0]),2)

    def test_secret_and_size_rejection(self):
        for text in ['', 'sk-fish-'+'a'*32, '字'*200001]:
            with self.assertRaises(ReaderError): validate_text(text)

    def test_mp3_structure_rejects_errors_and_truncation(self):
        self.assertEqual(inspect_mp3(MP3)['frames'],3)
        for bad in [b'',b'{"error":"failed"}',MP3[:-1]]:
            with self.assertRaises(ReaderError): inspect_mp3(bad)

    def test_cache_identity_corruption_limit_and_clear(self):
        library = Library(self.home)
        self.addCleanup(library.close)
        first = audio_key('第一段',VOICE)
        self.assertNotEqual(first,audio_key('不同文字',VOICE))
        self.assertNotEqual(first,audio_key('第一段','0'*32))
        item = library.put(first,MP3)
        self.assertEqual(library.get(first).size,len(MP3))
        item.path.write_bytes(b'bad')
        self.assertIsNone(library.get(first))
        library.put(first,MP3); second=audio_key('第二段',VOICE); library.put(second,MP3)
        library.limit_mb = len(MP3)/1048576 + .0001
        library.protected={second}; library.prune()
        self.assertIsNone(library.get(first)); self.assertIsNotNone(library.get(second))
        library.protected.clear(); library.prune(clear=True); self.assertEqual(library.stats()['count'],0)

    def test_progress_contains_no_chat_text(self):
        library = Library(self.home); self.addCleanup(library.close)
        private='不得写入数据库的聊天内容'
        doc=document_id([Message('assistant',private)],False,VOICE)
        library.save_progress(doc,4,1200)
        self.assertEqual(library.load_progress(doc),(4,1200,0))
        library.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        self.assertNotIn(private.encode(),(self.home/'data/desktop/library.sqlite3').read_bytes())


class FakeReply(QObject):
    readyRead=Signal(); finished=Signal()
    def __init__(self,status,body,headers,hold=False,net_error=QNetworkReply.NetworkError.NoError,err_str=''):
        super().__init__(); self.status=status; self.body=body; self.headers=headers; self.cancelled=False; self.done=False
        self.net_error=net_error; self.err_str=err_str
        if not hold: QTimer.singleShot(1,self.deliver)
    def deliver(self):
        if not self.done: self.readyRead.emit(); self.done=True; self.finished.emit()
    def readAll(self):
        result,self.body=self.body,b''; return QByteArray(result)
    def attribute(self,_name): return self.status
    def rawHeaderPairs(self): return [(QByteArray(k.encode()),QByteArray(v.encode())) for k,v in self.headers.items()]
    def error(self): return QNetworkReply.NetworkError.OperationCanceledError if self.cancelled else self.net_error
    def errorString(self): return self.err_str
    def abort(self):
        self.cancelled=True
        if not self.done: self.done=True; self.finished.emit()


class FakeManager:
    def __init__(self):
        self.calls=[]; self.price=PRICE; self.tts_status=200; self.tts_body=MP3; self.echo=None; self.hold_post=False
        self.net_error=QNetworkReply.NetworkError.NoError; self.err_str=''
    def get(self,request):
        url=request.url().toString(); self.calls.append(('GET',request,None))
        if self.net_error != QNetworkReply.NetworkError.NoError:
            return FakeReply(None, b'', {}, net_error=self.net_error, err_str=self.err_str)
        if url==PRICE_URL: return FakeReply(200,self.price.encode(),{})
        if '/model/' in url: return FakeReply(200,json.dumps({'_id':VOICE,'type':'tts','state':'trained'}).encode(),{})
        return FakeReply(200,b'{"credit":"0"}',{})
    def post(self,request,body):
        self.calls.append(('POST',request,bytes(body)))
        headers={'content-type':'audio/mpeg'}
        if self.echo: headers['model']=self.echo
        self.last_reply=FakeReply(self.tts_status,self.tts_body,headers,self.hold_post,net_error=self.net_error,err_str=self.err_str)
        return self.last_reply


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='desktop-network-'); self.addCleanup(self.tmp.cleanup)
        self.cfg=ConfigStore(Path(self.tmp.name)); self.cfg.set_key('offline-native-test'); self.cfg.save()
        self.addCleanup(self.cfg.clear_key)
        self.client=FishClient(self.cfg); self.fake=FakeManager(); self.client.manager=self.fake
        self.results=[]; self.errors=[]

    def test_exact_header_not_body_no_redirect_and_no_paid_fallback(self):
        # Simulate a date after the former cutoff, regardless of the test machine's clock.
        with patch('reader_app.config.datetime', create=True) as clock:
            clock.now.return_value = datetime(2026, 12, 1, tzinfo=timezone.utc)
            self.client.synthesize('测试',VOICE,lambda *value:self.results.append(value),self.errors.append)
            spin()
        self.assertFalse(self.errors); self.assertEqual(len(self.results),1)
        post=[call for call in self.fake.calls if call[0]=='POST']
        self.assertEqual(len(post),1)
        self.assertEqual(bytes(post[0][1].rawHeader('model')),MODEL.encode())
        self.assertNotIn('model',json.loads(post[0][2]))
        self.assertEqual(post[0][1].attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute),QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        self.assertEqual(self.client.tts_attempts,1)

    def test_price_failure_stops_before_tts(self):
        self.fake.price=PRICE.replace('0.00','15.00')
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append); spin()
        self.assertIn('未发送合成请求', self.errors[0]); self.assertEqual(self.client.tts_attempts,0)
        self.assertEqual(self.client.failure_kind, 'priced')

    def test_402_and_wrong_server_echo_stop_without_retry(self):
        self.fake.tts_status=402
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append); spin()
        self.assertEqual(self.client.tts_attempts,1); self.assertIn('HTTP 402', self.errors[0])
        self.fake.tts_status=200; self.fake.echo='s2.1-pro'; self.errors.clear()
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append); spin()
        self.assertEqual(len(self.results),0); self.assertTrue(self.errors)

    def test_cancel_preflight_prevents_tts(self):
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append)
        self.client.cancel(); spin()
        self.assertEqual(self.client.tts_attempts,0); self.assertFalse(self.results); self.assertFalse(self.errors)

    def test_error_classification_keeps_402_fatal_and_503_recoverable(self):
        for status,kind in ((402,'policy'),(503,'service'),(429,'rate_limit')):
            self.fake.tts_status=status; self.errors.clear()
            before=self.client.tts_attempts
            self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append); spin()
            self.assertTrue(self.errors); self.assertEqual(self.client.failure_kind,kind)
            self.assertEqual(self.client.failure_status, status)
            self.assertEqual(self.client.tts_attempts,before+1)

    def test_pause_holds_local_rate_wait_until_explicit_resume(self):
        self.client.starts.extend([time.monotonic()]*20)
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append)
        self.client.set_paused(True); self.client.starts.clear(); spin()
        self.assertFalse(self.fake.calls); self.assertEqual(self.client.tts_attempts,0)
        self.client.set_paused(False); spin()
        self.assertEqual(self.client.tts_attempts,1); self.assertTrue(self.results)

    def test_cancel_aborts_active_tts_without_retry_or_stale_result(self):
        self.fake.hold_post=True
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append); spin()
        self.assertEqual(self.client.tts_attempts,1); self.assertEqual(len(self.client.pending),1)
        self.client.cancel(); spin()
        self.assertTrue(self.fake.last_reply.cancelled); self.assertFalse(self.client.pending)
        self.assertFalse(self.results); self.assertFalse(self.errors); self.assertEqual(self.client.tts_attempts,1)

    def test_unsafe_url_or_tampered_model_never_uses_network(self):
        self.client._request('GET','https://example.com',None,lambda *v:self.results.append(v),self.errors.append); spin()
        self.assertEqual(len(self.fake.calls),0)
        self.cfg.path.write_text('{"model":"drama-3"}')
        self.client.synthesize('测试',VOICE,lambda *v:self.results.append(v),self.errors.append); spin()
        self.assertEqual(len(self.fake.calls),0)

    def test_network_and_http_errors_include_diagnostic_details(self):
        self.fake.net_error = QNetworkReply.NetworkError.ProxyConnectionRefusedError
        self.fake.err_str = 'Connection refused by proxy'
        self.client.synthesize('测试', VOICE, lambda *v: self.results.append(v), self.errors.append); spin()
        self.assertIn('Connection refused by proxy', self.errors[0])
        self.assertIn('TLS:', self.errors[0])

        self.fake.net_error = QNetworkReply.NetworkError.NoError
        self.fake.err_str = ''
        self.fake.tts_status = 400
        self.fake.tts_body = json.dumps({'detail': 'Invalid reference audio'}).encode()
        self.errors.clear()
        self.client.synthesize('测试', VOICE, lambda *v: self.results.append(v), self.errors.append); spin()
        self.assertIn('HTTP 400', self.errors[0])
        self.assertIn('Invalid reference audio', self.errors[0])

    def test_price_ttl_cache_skips_repeat_fetch_and_force_price_refetches(self):
        self.client.synthesize('第一句', VOICE, lambda *v: self.results.append(v), self.errors.append); spin()
        self.client.synthesize('第二句', VOICE, lambda *v: self.results.append(v), self.errors.append); spin()
        price_gets = [c for c in self.fake.calls if c[0] == 'GET' and c[1].url().toString() == PRICE_URL]
        self.assertEqual(len(price_gets), 1)
        self.fake.price = PRICE.replace('0.00', '15.00')
        self.errors.clear()
        self.client.synthesize('第三句', VOICE, lambda *v: self.results.append(v), self.errors.append, force_price=True); spin()
        self.assertEqual(self.client.failure_kind, 'priced')
        self.assertIn('未发送合成请求', self.errors[0])

    def test_dubbing_mp3_merge_silence_and_srt_generation(self):
        id3_header = b'ID3\x03\x00\x00\x00\x00\x00\x00'
        tagged = id3_header + MP3 + b'TAG' + bytes(125)
        stripped, meta = strip_mp3_tags(tagged)
        self.assertEqual(stripped, MP3)
        self.assertEqual(meta['frames'], 3)
        silence = generate_silence_mp3(500, version=meta['version'], sample_rate=meta['sample_rate'], channel_mode=meta['channel_mode'])
        self.assertGreaterEqual(inspect_mp3(silence)['duration_ms'], 490)
        merged, timeline, total_ms = merge_mp3_segments([('第一句台词。', tagged), ('第二句台词。', MP3)], gap_seconds=0.5)
        self.assertEqual(inspect_mp3(merged)['duration_ms'], total_ms)
        self.assertGreater(total_ms, meta['duration_ms'] * 2 + 450)
        self.assertEqual(len(timeline), 2)
        self.assertEqual(timeline[0]['start_ms'], 0)
        self.assertGreater(timeline[1]['start_ms'], timeline[0]['end_ms'])
        srt = format_srt(timeline)
        self.assertIn('1\n00:00:00,000 --> ', srt)
        self.assertIn('第一句台词。', srt)
        self.assertIn('2\n', srt)
        self.assertIn('第二句台词。', srt)


if __name__=='__main__': unittest.main(verbosity=2)
