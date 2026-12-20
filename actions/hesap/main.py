"""Panel aralığına göre hesap denetimi; Guard kodu istemez ve hesap sırlarını loglamaz.

3. adım SQL sözleşmesi (bu dosya tablo/politika oluşturmaz):
* paylasimli_hesaplar.aktif: yönetici denetim tercihi; hatali hesap da tekrar denenir.
* ph_hesap_denetim_kaydet(p_hesap, p_cookie, p_yeni_cookie, p_durum,
  p_hata_mesaji, p_kaynak='bot'): tek transaction içinde eski çerezi/hesap bilgilerini doğrular,
  yeni çerezi ve durum/hata zamanını kaydeder; hatali sonucunda hesaba bağlı
  TÜM urunler.aktif=false yapar (paylasimli_hesap_id, eski hesap_no eşleşmesi),
  phdenetim:<hesap_no> admin uyarısını yazar. gecici_hata satışa dokunmaz.
  Sonuç: kaydedildi, bildir, kontrol_at, etkilenen, oyunlar (ad listesi).
  Tekrarlı başarısız testte bildirim yalnız önceki gönderim başarısızsa tekrarlanır.
* ph_denetim_bildirim(p_hesap_no, p_kontrol_at): başarılı bildirimi işaretler.
* ayarlar.paylasimli_webhook_url: string veya {url, chat_id}; eski
  phdenetim:ayar.webhook değeri de okunur. Telegram sendMessage için chat_id gerekir.

Çalıştırma: python actions/hesap/main.py; ağsız test: aynı komuta --self-test ekleyin.
"""
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests

BASE = 'https://paylasimlihesap.com'
PEAK = 'https://api.peak.fo/solve'
SITEKEY_PATTERNS = (
    r'data-sitekey=["\']([0-9A-Za-z_-]{10,})["\']',
    r'sitekey["\']?\s*[:=]\s*["\'](0x[0-9A-Za-z_-]{8,})["\']',
    r'["\'](0x4[0-9A-Za-z_-]{15,})["\']',
)


@dataclass(frozen=True)
class Result:
    durum: str
    mesaj: str = ''
    cookie: str = ''


def cerez_normalize(cookie):
    value = str(cookie or '').strip()
    if not value or '\r' in value or '\n' in value:
        return ''
    token = re.search(r'(?:^|;\s*)auth_token=([^;]+)', value)
    if token:
        return f'auth_token={token.group(1).strip()}'
    if '=' in value or ';' in value or re.search(r'\s', value):
        return ''
    return f'auth_token={value}'


def json_oku(response):
    try:
        return response.json()
    except ValueError:
        return None


def siniflandir(status, body, content_type):
    if status == 401:
        return 'oturum_yenile'
    if status == 200 and 'application/json' in content_type and isinstance(body, (dict, list)):
        if isinstance(body, dict) and body.get('success') is False:
            return 'gecici_hata'
        return 'ok'
    # 403 / HTML challenge / 429 / 5xx asla şifre hatası değildir.
    return 'gecici_hata'


def guvenli_hata(value, secrets=()):
    """Ham yanıtı değil hata alanlarını kullan; hesap/env sırlarını maskele."""
    import json
    from urllib.parse import quote
    if isinstance(value, dict):
        value = ' | '.join(str(value[k]) for k in ('code', 'message', 'error', 'details', 'hint')
                           if isinstance(value.get(k), str)) or 'Hata ayrıntısı yok.'
    text = re.sub(r'<[^>]+>', ' ', str(value))
    private = list(secrets) + [v for k, v in os.environ.items()
                               if any(word in k.upper() for word in ('KEY', 'SECRET', 'TOKEN', 'PASSWORD'))]
    for secret in sorted((str(v) for v in private if v), key=len, reverse=True):
        for variant in (secret, json.dumps(secret)[1:-1], quote(secret, safe='')):
            text = text.replace(variant, '[gizlendi]')
    text = re.sub(r'(?i)(["\']?(?:password|sifre|şifre|cookie|auth_token|token|secret|authorization)["\']?\s*[:=]\s*)(?:"[^"\n]*"|\'[^\'\n]*\'|[^\s,;}]+)',
                  r'\1[gizlendi]', text)
    text = re.sub(r'https?://[^\s]+', '[adres gizlendi]', text)
    return re.sub(r'\s+', ' ', text).strip()[:700]


def yanit_hatasi(response, secrets=()):
    body = json_oku(response)
    return f'HTTP {response.status_code}: {guvenli_hata(body if isinstance(body, dict) else response.text, secrets)}'


def sirlar(value):
    if isinstance(value, dict):
        return [secret for key, item in value.items()
                for secret in (sirlar(item) if isinstance(item, (dict, list)) else
                               [item] if any(word in key.lower() for word in ('sifre', 'password', 'cookie', 'token', 'kullanici')) else [])]
    if isinstance(value, list):
        return [secret for item in value for secret in sirlar(item)]
    return []


def kontrol(cookie, http=requests):
    normalized = cerez_normalize(cookie)
    try:
        response = http.get(f'{BASE}/api/library', headers={
            'Cookie': normalized, 'Accept': 'application/json',
            'Origin': BASE, 'Referer': f'{BASE}/kutuphane',
        }, timeout=20, allow_redirects=False)
        state = siniflandir(response.status_code, json_oku(response), response.headers.get('Content-Type', ''))
        message = '' if state == 'ok' else (
            f'Cloudflare erişim engeli ({yanit_hatasi(response, [cookie])}); Peak kullanılmadı.' if response.status_code == 403
            else f'Oturum kontrolü tamamlanamadı ({yanit_hatasi(response, [cookie])}).')
        return Result(state, message)
    except requests.RequestException as error:
        return Result('gecici_hata', f'Oturum kontrolünde bağlantı hatası: {guvenli_hata(error, [cookie])}')


def iki_fa_gerekli(body):
    if not isinstance(body, dict):
        return False
    if any(body.get(k) for k in ('requires_2fa', 'requires2fa', 'two_factor', 'twoFactor', 'need_2fa', 'totp_required', '2fa_required')):
        return True
    message = str(body.get('message') or body.get('error') or '').lower()
    return any(k in message for k in ('2fa', 'two-factor', 'authenticator', 'iki aşamalı', 'doğrulama kodu'))


def sifre_hatali(status, body):
    # WAF/servis/2FA hataları yüzünden bütün oyunları yanlışlıkla kapatma.
    if status not in (200, 400, 401, 422) or not isinstance(body, dict) or iki_fa_gerekli(body):
        return False
    message = str(body.get('message') or body.get('error') or '')
    return bool(re.search(
        r'invalid (?:password|credentials)|incorrect (?:password|credentials)|wrong password|'
        r'[şs]ifre (?:yanl[ıi][şs]|hatal[ıi])|yanl[ıi][şs] [şs]ifre|'
        r'(?:girdi[ğg]in )?bilgiler hatal[ıi]|giri[şs] bilgileri.*(?:yanl[ıi][şs]|hatal[ıi])',
        message, re.I)) or (status == 401 and body.get('success') is False)


def yenile(hesap, peak_key, http=requests, session_factory=requests.Session):
    """Yalnız kontrol() gerçek HTTP 401 döndürdüğünde çağrılır; tek Peak denemesi."""
    if not peak_key:
        return Result('gecici_hata', 'PEAK_API_KEY_HESAP yapılandırılmamış.')
    if not hesap.get('kullanici') or not hesap.get('sifre'):
        return Result('hatali', 'Şifre değişti, acil müdahale: hesap giriş bilgileri eksik.')
    with session_factory() as session:
        session.headers.update({'Accept': 'application/json', 'Origin': BASE, 'Referer': f'{BASE}/'})
        try:
            page = session.get(f'{BASE}/', timeout=20, allow_redirects=False)
            if page.status_code != 200:
                return Result('gecici_hata', f'Giriş sayfası erişilemiyor ({yanit_hatasi(page, sirlar(hesap))}); Peak kullanılmadı.')
            sitekey = next((match.group(1) for pattern in SITEKEY_PATTERNS
                            if (match := re.search(pattern, page.text or ''))), None)
            if not sitekey:
                return Result('gecici_hata', 'Turnstile sitekey bulunamadı; Peak kullanılmadı.')
            solved = http.post(PEAK, headers={'X-API-Key': peak_key, 'Content-Type': 'application/json'},
                               json={'task_type': 'turnstiletaskproxyless', 'url': f'{BASE}/', 'sitekey': sitekey},
                               timeout=120, allow_redirects=False)
            solution = json_oku(solved)
            data = solution.get('data') if isinstance(solution, dict) else None
            token = data.get('token') if isinstance(data, dict) else None
            if not solved.ok or not isinstance(solution, dict) or solution.get('success') is not True or not token:
                return Result('gecici_hata', f'Peak çözümü alınamadı ({yanit_hatasi(solved, sirlar(hesap) + [peak_key])}); hesap şifresi hatalı olarak işaretlenmedi.')
            login = session.post(f'{BASE}/api/auth/login', json={
                'username': hesap['kullanici'], 'password': hesap['sifre'], 'remember': True,
                'turnstile': token, 'cf-turnstile-response': token,
            }, timeout=30, allow_redirects=False)
            body = json_oku(login)
            if sifre_hatali(login.status_code, body):
                return Result('hatali', f'Şifre değişti, acil müdahale: giriş bilgileri sağlayıcı tarafından reddedildi ({yanit_hatasi(login, sirlar(hesap) + [token])}).')
            if iki_fa_gerekli(body) or login.status_code in (202, 206):
                # Bilinmeyen 2FA endpoint'lerini deneme, yanlış şifre olarak işaretleme.
                return Result('gecici_hata', 'Giriş için iki aşamalı doğrulama gerekli; yönetici müdahalesi bekleniyor.')
            if not login.ok or not isinstance(body, dict) or body.get('success') is False:
                return Result('gecici_hata', f'Giriş tamamlanamadı ({yanit_hatasi(login, sirlar(hesap) + [token])}).')
            tokens = [c.value for c in session.cookies if c.name == 'auth_token']
            cookie = cerez_normalize(tokens[-1] if tokens else '')
            if not cookie:
                return Result('gecici_hata', 'Giriş yanıtında auth_token çerezi bulunamadı.')
            verified = kontrol(cookie, http=session)
            if verified.durum == 'ok':
                return Result('ok', cookie=cookie)
            if verified.durum == 'oturum_yenile':
                return Result('hatali', 'Şifre değişti, acil müdahale: yeni giriş oturumu sağlayıcı tarafından reddedildi.')
            return verified
        except requests.RequestException as error:
            return Result('gecici_hata', f'Giriş yenilemede bağlantı hatası: {guvenli_hata(error, sirlar(hesap))}; satış durumu değiştirilmedi.')


def denetle(hesap, peak_key, http=requests, session_factory=requests.Session):
    result = kontrol(hesap.get('cookie'), http)
    if result.durum == 'oturum_yenile':
        return yenile(hesap, peak_key, http, session_factory)
    return result


class Database:
    def __init__(self):
        self.url = os.environ.get('SUPABASE_URL', '').rstrip('/')
        key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '')
        if not self.url.startswith('https://') or not key:
            raise RuntimeError('SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY eksik.')
        self.headers = {'apikey': key, 'Content-Type': 'application/json'}
        if not key.startswith('sb_'):
            self.headers['Authorization'] = f'Bearer {key}'

    def call(self, method, path, **kwargs):
        headers = kwargs.pop('headers', self.headers)
        try:
            response = requests.request(method, f'{self.url}/rest/v1/{path}', headers=headers,
                                        timeout=30, allow_redirects=False, **kwargs)
        except requests.RequestException as error:
            raise RuntimeError(f'SQL bağlantısı başarısız: {guvenli_hata(error, sirlar(kwargs))}') from None
        if not response.ok:
            detail = f'SQL işlemi başarısız ({yanit_hatasi(response, sirlar(kwargs))}).'
            print(detail, file=sys.stderr)
            raise RuntimeError(detail)
        return response.json() if response.content else None

    def setting(self, key):
        rows = self.call('GET', 'ayarlar', params={'select': 'deger', 'anahtar': f'eq.{key}'})
        return rows[0]['deger'] if rows else None

    def due(self, force=False, now=None):
        if force:
            return True
        minutes = self.setting('paylasimli_kontrol_dakika')
        try:
            minutes = int(minutes)
        except (ValueError, TypeError):
            minutes = 60
        if not 5 <= minutes <= 1440 or minutes % 5:
            minutes = 60
        last = self.setting('phdenetim:son')
        if not isinstance(last, dict) or not last.get('kontrol_at'):
            return True
        try:
            previous = datetime.fromisoformat(str(last['kontrol_at']).replace('Z', '+00:00'))
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
        except ValueError:
            return True
        return ((now or datetime.now(timezone.utc)) - previous).total_seconds() >= minutes * 60

    def complete(self):
        self.call('POST', 'ayarlar', params={'on_conflict': 'anahtar'},
                  headers={**self.headers, 'Prefer': 'resolution=merge-duplicates'},
                  json={'anahtar': 'phdenetim:son', 'deger': {'kontrol_at': datetime.now(timezone.utc).isoformat()}})

    def webhook(self):
        value = self.setting('paylasimli_webhook_url')
        if isinstance(value, str):
            return {'url': value}
        if isinstance(value, dict) and value.get('url'):
            return value
        cfg = self.setting('phdenetim:ayar') or {}
        return {'url': cfg.get('paylasimli_webhook_url') or cfg.get('webhook') or '',
                'chat_id': cfg.get('chat_id')}

    def accounts(self):
        offset = 0
        while True:
            rows = self.call('GET', 'paylasimli_hesaplar', params={
                'select': 'id,hesap_no,kullanici,sifre,cookie', 'aktif': 'eq.true',
                'order': 'hesap_no.asc,id.asc', 'limit': 100, 'offset': offset,
            })
            if not rows:
                break
            yield from rows
            offset += len(rows)

    def save(self, hesap, result):
        saved = self.call('POST', 'rpc/ph_hesap_denetim_kaydet', json={
            'p_hesap': hesap['id'],
            # Snapshot: SQL test sırasında kullanıcı/şifre/çerez değişmişse sonucu atar.
            'p_cookie': {'cookie': hesap.get('cookie') or '', 'kullanici': hesap['kullanici'], 'sifre': hesap['sifre']},
            'p_yeni_cookie': result.cookie or None, 'p_durum': result.durum,
            'p_hata_mesaji': result.mesaj, 'p_kaynak': 'bot',
        })
        if not isinstance(saved, dict) or 'kaydedildi' not in saved:
            raise RuntimeError('Denetim SQL yanıtı geçersiz; 3. adım kurulumu gerekli.')
        return saved


def bildirim(cfg, hesap_no, saved, http=requests, kullanici=''):
    url = str(cfg.get('url') or '')
    parts = urlsplit(url)
    discord = parts.scheme == 'https' and parts.hostname in ('discord.com', 'discordapp.com') and bool(
        re.fullmatch(r'/api/webhooks/\d+/[A-Za-z0-9_-]+', parts.path))
    telegram = parts.scheme == 'https' and parts.hostname == 'api.telegram.org' and bool(
        re.fullmatch(r'/bot\d+:[A-Za-z0-9_-]+/sendMessage', parts.path))
    if parts.username or parts.password or parts.query or parts.fragment or parts.port not in (None, 443):
        return False
    if not discord and not (telegram and cfg.get('chat_id')):
        return False
    # Hesap parolası, çerez, TOTP, Peak anahtarı veya sağlayıcı ham yanıtı gönderilmez.
    games = saved.get('oyunlar') or []
    names = ', '.join(str(name) for name in games[:20]) if isinstance(games, list) else ''
    text = (f'🔴 Paylaşımlı Hesap {hesap_no}: Şifre değişti, acil müdahale. '
            f'{int(saved.get("etkilenen") or 0)} oyun satıştan çekildi.'
            + (f' Oyunlar: {names}' if names else ''))[:1800]
    count = int(saved.get('etkilenen') or 0)
    try:
        at = datetime.fromisoformat(str(saved.get('kontrol_at') or '').replace('Z', '+00:00'))
    except ValueError:
        at = datetime.now(timezone.utc)
    local = at.astimezone(timezone(timedelta(hours=3))).strftime('%d.%m.%Y %H:%M:%S')
    embed = {
        'author': {'name': 'Paylaşımlı Hesap Denetimi'},
        'title': '🔴 Paylaşımlı Hesap giriş / şifre hatası',
        'description': 'Hesaba giriş yapılamıyor. Şifreyi veya oturumu kontrol edip hesabı panelden yeniden test edin.',
        'color': 0xEF4444, 'timestamp': at.isoformat(),
        'fields': [
            {'name': 'Hesap', 'value': f'Hesap {hesap_no}', 'inline': True},
            {'name': 'Kullanıcı adı', 'value': str(kullanici or '—')[:256], 'inline': True},
            {'name': 'Satış durumu', 'value': '⛔ Satışa kapatıldı', 'inline': True},
            {'name': f'Etkilenen oyunlar ({count})',
             'value': ('\n'.join(f'• {name}' for name in games[:40])[:1024] if isinstance(games, list) and games
                       else 'Bağlı oyun yok')},
            {'name': 'Tespit saati', 'value': local, 'inline': True},
            {'name': 'Kaynak', 'value': 'Otomatik denetim', 'inline': True},
        ],
        'footer': {'text': 'Müşteriler kütüphaneden Destek Talebi Aç seçeneğini kullanabilir.'},
    }
    payload = ({'allowed_mentions': {'parse': []}, 'embeds': [embed]}
               if discord else {'chat_id': str(cfg['chat_id']), 'text': text})
    try:
        response = http.post(url, json=payload, timeout=15, allow_redirects=False)
        return response.ok and (discord or (isinstance(json_oku(response), dict) and json_oku(response).get('ok') is True))
    except requests.RequestException:
        return False


def main(force=False):
    db = Database()
    if not db.due(force):
        print('Paneldeki denetim aralığı henüz dolmadı; hesaplar test edilmedi.')
        return 0
    cfg = db.webhook()
    peak_key = os.environ.get('PEAK_API_KEY_HESAP', '')
    count, errors = 0, 0
    for hesap in db.accounts():
        try:
            result = denetle(hesap, peak_key)
            saved = db.save(hesap, result)
            if not saved['kaydedildi']:
                print('Hesap test sırasında değişti; eski sonuç uygulanmadı.')
                continue
            count += 1
            print(f'Hesap {hesap.get("hesap_no")}: {result.durum}. {guvenli_hata(result.mesaj, sirlar(hesap))}')
            if result.durum != 'ok':
                print(f'Hesap {hesap.get("hesap_no")}: {guvenli_hata(result.mesaj, sirlar(hesap))}', file=sys.stderr)
            if result.durum == 'gecici_hata':
                errors += 1
            if result.durum == 'hatali' and saved.get('bildir'):
                if bildirim(cfg, hesap['hesap_no'], saved, kullanici=hesap.get('kullanici') or ''):
                    db.call('POST', 'rpc/ph_denetim_bildirim', json={
                        'p_hesap_no': hesap['hesap_no'], 'p_kontrol_at': saved['kontrol_at']})
                    print('Hata bildirimi gönderildi.')
                else:
                    print('Hata kaydı korundu; webhook ayarı veya gönderimi başarısız.', file=sys.stderr)
                    errors += 1
        except (RuntimeError, requests.RequestException, ValueError, KeyError, TypeError) as error:
            print(f'Hesap {hesap.get("hesap_no")}: {guvenli_hata(error, sirlar(hesap))}. Diğer hesaplar denetleniyor.', file=sys.stderr)
            errors += 1
    print(f'{count} hesap denetlendi; {errors} tamamlanamayan işlem. Gizli veriler loglanmadı.')
    if not errors:
        db.complete()
    return 1 if errors else 0


def self_test():
    """Dosya sınırını koruyan, dış servise/veritabanına dokunmayan regresyon testleri."""
    import unittest
    from unittest.mock import MagicMock

    def response(status, body=None, text='', content_type='application/json'):
        r = MagicMock(status_code=status, ok=200 <= status < 300, text=text,
                      headers={'Content-Type': content_type})
        r.json.return_value = body
        return r

    class Tests(unittest.TestCase):
        def test_200_peak_maliyeti_yok(self):
            http = MagicMock()
            http.get.return_value = response(200, {'success': True})
            factory = MagicMock()
            self.assertEqual(denetle({'cookie': 'abc'}, 'peak-test', http, factory).durum, 'ok')
            http.post.assert_not_called()
            factory.assert_not_called()
            self.assertEqual(http.get.call_args.kwargs['headers']['Cookie'], 'auth_token=abc')

        def test_panel_araligi_dolmadan_erken_cikis(self):
            db = Database.__new__(Database)
            db.setting = MagicMock(side_effect=[30, {'kontrol_at': '2026-12-15T17:00:00Z'}])
            self.assertFalse(db.due(now=datetime(2026, 12, 15, 17, 29, tzinfo=timezone.utc)))
            self.assertEqual(db.setting.call_args_list[0].args, ('paylasimli_kontrol_dakika',))

        def test_aralik_sinirinda_denetim(self):
            db = Database.__new__(Database)
            db.setting = MagicMock(side_effect=[30, {'kontrol_at': '2026-12-15T17:00:00Z'}])
            self.assertTrue(db.due(now=datetime(2026, 12, 15, 17, 30, tzinfo=timezone.utc)))

        def test_force_ayar_okumadan_denetler(self):
            db = Database.__new__(Database)
            db.setting = MagicMock()
            self.assertTrue(db.due(force=True))
            db.setting.assert_not_called()

        def test_ilk_denetim_ve_gecersiz_ayar(self):
            db = Database.__new__(Database)
            db.setting = MagicMock(side_effect=['bozuk', None])
            self.assertTrue(db.due())

        def test_403_peak_maliyeti_yok(self):
            http = MagicMock()
            http.get.return_value = response(403, {'success': False, 'message': 'invalid password'})
            factory = MagicMock()
            self.assertEqual(denetle({'cookie': 'abc'}, 'peak-test', http, factory).durum, 'gecici_hata')
            http.post.assert_not_called()
            factory.assert_not_called()

        def test_401_yenileme_ve_yanlis_sifre(self):
            http, session, factory = MagicMock(), MagicMock(), MagicMock()
            http.get.return_value = response(401, {'success': False})
            http.post.return_value = response(200, {'success': True, 'data': {'token': 'test-token'}})
            factory.return_value.__enter__.return_value = session
            session.get.return_value = response(200, text='data-sitekey="0x4abcdefghijklmnop"')
            session.post.return_value = response(401, {'success': False, 'message': 'Girdiğin bilgiler hatalı.'})
            result = denetle({'cookie': 'old', 'kullanici': 'test', 'sifre': 'test'}, 'peak-test', http, factory)
            self.assertEqual(result.durum, 'hatali')
            self.assertIn('Şifre değişti, acil müdahale', result.mesaj)
            http.post.assert_called_once()
            self.assertEqual(http.post.call_args.args[0], PEAK)

        def test_yeni_cerez_dogrulama(self):
            http, session, factory = MagicMock(), MagicMock(), MagicMock()
            http.get.return_value = response(401)
            http.post.return_value = response(200, {'success': True, 'data': {'token': 'test-token'}})
            factory.return_value.__enter__.return_value = session
            session.get.side_effect = [response(200, text='data-sitekey="0x4abcdefghijklmnop"'), response(200, [])]
            session.post.return_value = response(200, {'success': True})
            session.cookies = [type('Cookie', (), {'name': 'auth_token', 'value': 'new'})()]
            result = denetle({'cookie': 'old', 'kullanici': 'test', 'sifre': 'test'}, 'peak-test', http, factory)
            self.assertEqual(result, Result('ok', cookie='auth_token=new'))
            http.post.assert_called_once()

        def test_gecici_yanitlarda_yenileme_yok(self):
            for status, body, content_type in [(429, {}, 'application/json'), (500, {}, 'application/json'),
                                               (200, None, 'text/html'), (200, {'success': False}, 'application/json')]:
                with self.subTest(status=status, body=body):
                    http, factory = MagicMock(), MagicMock()
                    http.get.return_value = response(status, body, content_type=content_type)
                    self.assertEqual(denetle({}, 'peak-test', http, factory).durum, 'gecici_hata')
                    factory.assert_not_called()
                    http.post.assert_not_called()

        def test_sifre_hatasi_ile_2fa_ayrimi(self):
            self.assertTrue(sifre_hatali(400, {'message': 'bilgiler hatalı'}))
            self.assertFalse(sifre_hatali(403, {'message': 'invalid password'}))
            self.assertFalse(sifre_hatali(401, {'success': False, 'requires_2fa': True}))

        def test_normalizasyon(self):
            self.assertEqual(cerez_normalize('auth_token=abc; Path=/'), 'auth_token=abc')
            self.assertEqual(cerez_normalize('other=x; auth_token=abc'), 'auth_token=abc')
            self.assertEqual(cerez_normalize('abc'), 'auth_token=abc')
            self.assertEqual(cerez_normalize('other=x'), '')
            self.assertEqual(cerez_normalize('abc\r\nx=y'), '')

        def test_atomik_kayit_sozlesmesi(self):
            db = Database.__new__(Database)
            db.call = MagicMock(return_value={'kaydedildi': True})
            hesap = {'id': 'test-id', 'kullanici': 'test', 'sifre': 'private', 'cookie': 'old'}
            db.save(hesap, Result('hatali', 'Şifre değişti, acil müdahale'))
            args = db.call.call_args
            self.assertEqual(args.args, ('POST', 'rpc/ph_hesap_denetim_kaydet'))
            self.assertEqual(args.kwargs['json']['p_durum'], 'hatali')
            self.assertEqual(args.kwargs['json']['p_kaynak'], 'bot')
            self.assertEqual(args.kwargs['json']['p_cookie']['cookie'], 'old')

        def test_rpc_hatasi_ayrintili_ve_guvenli(self):
            from unittest.mock import patch
            import contextlib
            import io
            db = Database.__new__(Database)
            db.url, db.headers = 'https://example.test', {}
            r = response(404, {'code': 'PGRST202', 'message': 'RPC p_kaynak missing',
                               'details': 'password="private-pass" cookie=private-cookie'})
            out = io.StringIO()
            with patch.object(requests, 'request', return_value=r), contextlib.redirect_stderr(out):
                with self.assertRaisesRegex(RuntimeError, 'HTTP 404.*PGRST202'):
                    db.call('POST', 'rpc/ph_hesap_denetim_kaydet', json={
                        'p_cookie': {'sifre': 'private-pass', 'cookie': 'private-cookie'}})
            self.assertIn('p_kaynak missing', out.getvalue())
            self.assertNotIn('private-pass', out.getvalue())
            self.assertNotIn('private-cookie', out.getvalue())

        def test_main_hesap_hatasini_loglar_ve_devam_eder(self):
            from unittest.mock import patch
            import contextlib
            import io
            db = MagicMock()
            db.due.return_value = True
            db.accounts.return_value = [
                {'id': 'one', 'hesap_no': 1, 'kullanici': 'user-one', 'sifre': 'secret-one'},
                {'id': 'two', 'hesap_no': 2, 'kullanici': 'user-two', 'sifre': 'secret-two'}]
            db.save.side_effect = [RuntimeError('HTTP 404 PGRST202 secret-one'), {'kaydedildi': True}]
            out = io.StringIO()
            with patch.dict(globals(), Database=MagicMock(return_value=db), denetle=MagicMock(return_value=Result('ok'))), \
                    contextlib.redirect_stderr(out), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(force=True), 1)
            self.assertEqual(db.save.call_count, 2)
            self.assertIn('HTTP 404 PGRST202', out.getvalue())
            self.assertNotIn('secret-one', out.getvalue())
            db.complete.assert_not_called()

        def test_hata_ayrintisinda_ozel_karakterli_sirlar(self):
            secret = 'pass"word'
            self.assertNotIn(secret, guvenli_hata('Hata: ' + secret, [secret]))
            self.assertIn('HTTP 429', yanit_hatasi(response(429, {'message': 'Too many requests'})))

        def test_discord_gizli_veri_gondermez(self):
            http = MagicMock()
            http.post.return_value = response(204)
            saved = {'oyunlar': ['Poppy Playtime'], 'etkilenen': 1, 'cookie': 'private-cookie', 'sifre': 'private-password'}
            self.assertTrue(bildirim({'url': 'https://discord.com/api/webhooks/123/test'}, 8, saved, http))
            payload = str(http.post.call_args.kwargs['json'])
            self.assertIn('Poppy Playtime', payload)
            self.assertNotIn('private-cookie', payload)
            self.assertNotIn('private-password', payload)

        def test_telegram_json(self):
            http = MagicMock()
            http.post.return_value = response(200, {'ok': True})
            self.assertTrue(bildirim({'url': 'https://api.telegram.org/bot123:test/sendMessage', 'chat_id': '-100123'},
                                    8, {'etkilenen': 2}, http))
            self.assertEqual(http.post.call_args.kwargs['json']['chat_id'], '-100123')

        def test_keyfi_webhook_adresine_gondermez(self):
            http = MagicMock()
            self.assertFalse(bildirim({'url': 'https://example.org/collect'}, 8, {}, http))
            http.post.assert_not_called()

        def test_yalniz_aktif_hesaplar_sirali(self):
            db = Database.__new__(Database)
            db.call = MagicMock(side_effect=[[{'id': 'test'}], []])
            self.assertEqual(list(db.accounts()), [{'id': 'test'}])
            params = db.call.call_args_list[0].kwargs['params']
            self.assertEqual(params['aktif'], 'eq.true')
            self.assertEqual(params['order'], 'hesap_no.asc,id.asc')

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    try:
        sys.exit(self_test() if '--self-test' in sys.argv else main(force='--force' in sys.argv))
    except (RuntimeError, requests.RequestException, ValueError, TypeError) as error:
        print(f'Denetim başlatılamadı: {guvenli_hata(error)}', file=sys.stderr)
        sys.exit(1)
