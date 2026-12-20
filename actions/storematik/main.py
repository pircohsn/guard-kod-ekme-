"""Storematik health checks on GitHub. Never solves or bypasses WAF challenges."""
import argparse
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests

BASE = 'https://www.storematik.com/'
SM_HESAPLAR_ANAHTARI = 'storematik_hesaplar'
JOURNAL = 'smdenetim_gunluk'
LEGACY_JOURNAL = 'smdenetim:gunlukler'


def now():
    return datetime.now(timezone.utc).isoformat()


def classify(status, html, url):
    if status in (403, 429, 503) or status >= 500 or re.search(r'<title[^>]*>\s*Just a moment', html, re.I):
        return 'gecici_hata'
    if status != 200:
        return 'gecici_hata'
    text = re.sub(r'<[^>]*>', ' ', html)
    if re.search(r'bilgiler\s+hatal[ıi]|(?:şifre|password).*(?:yanlış|hatalı|invalid)', text, re.I):
        return 'giris_hatasi'
    if re.search(r'/(?:kayit-ol|giris-yap)(?:[/?#]|$)', url) and re.search(r'<input[^>]*type=[\"\']password', html, re.I):
        return 'giris_hatasi'
    if re.search(r'cikis-yap|logout|çıkış', html, re.I):
        return 'ok'
    return 'gecici_hata'


def check(account):
    if not account.get('kullanici') or not account.get('sifre'):
        return 'giris_hatasi'
    # Fresh session per account; no shared cookies or credentials in logs.
    with requests.Session() as session:
        session.headers['User-Agent'] = 'Mozilla/5.0 StorematikHealthCheck/1.0'
        try:
            page = session.get(BASE + 'giris-yap', timeout=25)
            if page.status_code != 200 or re.search(r'<title[^>]*>\s*Just a moment', page.text, re.I):
                return 'gecici_hata'
            csrf = re.search(r'name=[\"\']_token[\"\'][^>]*value=[\"\']([^\"\']+)', page.text, re.I)
            if not csrf:
                csrf = re.search(r'name=[\"\']csrf-token[\"\'][^>]*content=[\"\']([^\"\']+)', page.text, re.I)
            if not csrf:
                return 'gecici_hata'
            result = session.post(
                BASE + 'giris-yap',
                data={'login': account['kullanici'], 'password': account['sifre'], '_token': csrf.group(1)},
                headers={'Origin': BASE.rstrip('/'), 'Referer': page.url},
                timeout=25,
            )
            state = classify(result.status_code, result.text, result.url)
            if state != 'gecici_hata' or result.status_code != 200:
                return state
            if re.search(r'<title[^>]*>\s*Just a moment', result.text, re.I):
                return 'gecici_hata'
            library = session.get(BASE + 'oyunlarim', timeout=25)
            return classify(library.status_code, library.text, library.url)
        except requests.RequestException:
            return 'gecici_hata'


class DB:
    def __init__(self):
        url = os.environ.get('SUPABASE_URL', '').strip().rstrip('/')
        secret = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '').strip()
        if not url or not secret:
            raise RuntimeError('SUPABASE_URL veya SUPABASE_SERVICE_ROLE_KEY eksik.')
        self.base = url + '/rest/v1/'
        self.session = requests.Session()
        headers = {'apikey': secret, 'Content-Type': 'application/json'}
        if not secret.startswith('sb_'):
            headers['Authorization'] = 'Bearer ' + secret
        self.session.headers.update(headers)

    def call(self, method, table, params=None, data=None):
        response = self.session.request(
            method,
            self.base + table,
            params=params,
            json=data,
            headers={'Prefer': 'resolution=merge-duplicates,return=representation'},
            timeout=30,
        )
        if not response.ok:
            detay = response.text[:200] if response.text else ''
            raise RuntimeError('Veritabanı işlemi başarısız (HTTP %s): %s' % (response.status_code, detay))
        return response.json() if response.content else []

    def setting(self, key):
        rows = self.call('GET', 'ayarlar', {'select': 'deger', 'anahtar': 'eq.' + key})
        return rows[0]['deger'] if rows else None

    def save(self, key, value):
        self.call('POST', 'ayarlar', {'on_conflict': 'anahtar'}, {'anahtar': key, 'deger': value})

    def accounts(self):
        envelope = self.setting(SM_HESAPLAR_ANAHTARI) or {}
        if isinstance(envelope.get('hesaplar'), list):
            return sorted(envelope['hesaplar'], key=lambda a: int(a['hesap_no']))
        old = self.setting('storematik_hesap') or {}
        return [dict(old, hesap_no=1)] if old.get('kullanici') else []


def health(previous, state, number):
    previous = previous or {}
    value = {'hesap_no': number, 'kontrol_at': now(), 'durum': previous.get('durum', 'gecici_hata') if state == 'gecici_hata' else state, 'son_durum': state}
    value['detay'] = {'ok': 'Bağlantı başarılı.', 'giris_hatasi': 'Giriş bilgileri reddedildi.', 'gecici_hata': 'Bağlantı doğrulanamadı; WAF, hız sınırı veya ağ sorunu olabilir. Önceki satış durumu korundu.'}[state]
    if value['durum'] == 'giris_hatasi' and previous.get('bildirim_at'):
        value['bildirim_at'] = previous['bildirim_at']
    return value


def linked_products(db, number):
    ids = []
    offset = 0
    while True:
        rows = db.call('GET', 'ayarlar', {'select': 'anahtar,deger', 'anahtar': 'like.urunsmhesap:*', 'order': 'anahtar', 'offset': offset, 'limit': 500})
        ids.extend(int(r['anahtar'].split(':')[1]) for r in rows if int((r.get('deger') or {}).get('hesap_no', 0)) == number)
        if len(rows) < 500:
            break
        offset += 500
    products = []
    for start in range(0, len(ids), 100):
        products.extend(db.call('GET', 'urunler', {'select': 'id,ad,aktif', 'site_id': 'eq.storematik', 'id': 'in.(%s)' % ','.join(map(str, ids[start:start+100]))}))
    return products


def set_products_active(db, product_ids, active):
    ids = sorted({int(product_id) for product_id in product_ids})
    for start in range(0, len(ids), 100):
        db.call('PATCH', 'urunler', {
            'site_id': 'eq.storematik',
            'id': 'in.(%s)' % ','.join(map(str, ids[start:start + 100])),
        }, {'aktif': active})


def notify(db, account, value, products):
    number = int(account['hesap_no'])
    config = db.setting('storematik_hata_webhook') or {}
    url = config.get('url', '') if isinstance(config, dict) else ''
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in ('discord.com', 'discordapp.com') or parts.username or parts.password or parts.port or parts.query or parts.fragment or not re.fullmatch(r'/api/webhooks/\d+/[A-Za-z0-9_-]+', parts.path):
        return 'ayarsiz'
    if value.get('bildirim_at'):
        return 'once_gonderildi'
    detected = datetime.fromisoformat(value['kontrol_at'].replace('Z', '+00:00')).astimezone(timezone(timedelta(hours=3)))
    payload = {'allowed_mentions': {'parse': []}, 'embeds': [{'title': 'Storematik giriş / şifre hatası', 'color': 0xef4444, 'timestamp': value['kontrol_at'], 'fields': [
        {'name': 'Hesap', 'value': 'Hesap %s' % number},
        {'name': 'Kullanıcı adı', 'value': str(account.get('kullanici', ''))[:1024] or 'Bilinmiyor'},
        {'name': 'Etkilenen oyunlar', 'value': '\n'.join(p['ad'] for p in products)[:1024] or 'Bağlı oyun yok'},
        {'name': 'Tespit saati', 'value': detected.strftime('%d.%m.%Y %H:%M:%S') + ' (Türkiye)'},
    ]}]}
    try:
        response = requests.post(url, json=payload, timeout=10, allow_redirects=False)
        if response.ok:
            value['bildirim_at'] = now()
            db.save('smdenetim:%s' % number, value)
            return 'gonderildi'
    except requests.RequestException:
        pass
    return 'basarisiz'


def persist(db, account, state, source):
    number = int(account['hesap_no'])
    fresh = next((a for a in db.accounts() if int(a['hesap_no']) == number), None)
    if not fresh or any(fresh.get(k) != account.get(k) for k in ('kullanici', 'sifre')):
        raise RuntimeError('Test sırasında hesap değişti; tekrar deneyin.')
    previous = db.setting('smdenetim:%s' % number)
    value = health(previous, state, number)
    db.save('smdenetim:%s' % number, value)
    products = linked_products(db, number) if state == 'giris_hatasi' else []
    if products:
        db.call('PATCH', 'urunler', {'site_id': 'eq.storematik', 'id': 'in.(%s)' % ','.join(str(p['id']) for p in products)}, {'aktif': False})
    journal = db.setting(JOURNAL) or []
    row = {'id': str(uuid.uuid4()), 'hesap_no': number, 'durum': state, 'kontrol_at': value['kontrol_at'], 'hata_mesaji': value['detay'], 'kaynak': source}
    db.save(JOURNAL, [row] + journal[:99])
    notification = notify(db, number, value, products) if state == 'giris_hatasi' else 'gerekmiyor'
    return dict(value, bildirim=notification)


def run(args):
    db = DB()
    request_id = os.environ.get('REQUEST_ID') or str(uuid.uuid4())
    key = 'smgithub:job:' + request_id
    source = 'manuel' if args.hesap_no else 'bot'
    results = []
    try:
        accounts = db.accounts()
        if args.hesap_no:
            accounts = [a for a in accounts if int(a['hesap_no']) == args.hesap_no]
            if not accounts:
                raise RuntimeError('Hesap bulunamadı: Hesap %s' % args.hesap_no)
        else:
            interval = int(db.setting('storematik_kontrol_dakika') or 30)
            last = db.setting('smdenetim_son') or {}
            if last.get('kontrol_at') and (datetime.now(timezone.utc) - datetime.fromisoformat(last['kontrol_at'].replace('Z', '+00:00'))).total_seconds() < max(5, interval) * 60:
                db.save(key, {'durum': 'atlandi', 'sonuclar': []})
                return
        db.save(key, {'durum': 'calisiyor', 'sonuclar': []})
        for index, account in enumerate(accounts):
            state = check(account)
            results.append(persist(db, account, state, source))
            print('Hesap %s: %s' % (account['hesap_no'], state))
            db.save(key, {'durum': 'calisiyor', 'sonuclar': results})
            if index + 1 < len(accounts):
                time.sleep(30 if state == 'gecici_hata' else 15)
        if not args.hesap_no:
            db.save('smdenetim_son', {'kontrol_at': now()})
        db.save(key, {'durum': 'tamamlandi', 'sonuclar': results})
    except Exception as err:
        hata_mesaji = str(err)[:200]
        try:
            db.save(key, {'durum': 'hata', 'sonuclar': results, 'hata': hata_mesaji})
        except Exception:
            pass
        raise
    finally:
        try:
            lock = db.setting('smgithub:kuyruk')
            if lock and lock.get('request_id') == request_id:
                db.call('PATCH', 'ayarlar', {'anahtar': 'eq.smgithub:kuyruk', 'deger': 'eq.' + json.dumps(lock, separators=(',', ':'))}, {'deger': dict(lock, bitis=0)})
        except Exception:
            pass


def self_test():
    import unittest
    class Tests(unittest.TestCase):
        def test_success(self):
            self.assertEqual(classify(200, '<a href="/cikis-yap">Çıkış</a>', BASE+'oyunlarim'), 'ok')
        def test_password(self):
            self.assertEqual(classify(200, 'Girdiğin bilgiler hatalı.', BASE), 'giris_hatasi')
        def test_waf(self):
            for status in (403, 429, 503):
                self.assertEqual(classify(status, 'Çıkış', BASE), 'gecici_hata')
            self.assertEqual(classify(200, '<title>Just a moment...</title>', BASE), 'gecici_hata')
        def test_unknown(self):
            self.assertEqual(classify(200, 'Welcome', BASE), 'gecici_hata')
        def test_preserve(self):
            self.assertEqual(health({'durum': 'ok'}, 'gecici_hata', 10)['durum'], 'ok')
            self.assertEqual(health({'durum': 'giris_hatasi'}, 'gecici_hata', 10)['durum'], 'giris_hatasi')
        def test_recovery(self):
            self.assertEqual(health({'durum': 'giris_hatasi'}, 'ok', 10)['durum'], 'ok')
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--hesap-no', type=int)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        sys.exit(self_test())
    try:
        run(args)
    except Exception as err:
        print('Storematik denetimi tamamlanamadı: %s' % err, file=sys.stderr)
        sys.exit(1)
