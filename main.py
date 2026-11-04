"""Selenium ile siteye giriş yapıp guard kodunu çeker ve Supabase'e yazar."""
import os, sys, time, requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ==========================================
# AYARLAR
# ==========================================
BASE = "https://paylasimlihesap.com/"
USER = os.environ.get("PAYLASIMLI_USER")
PASS = os.environ.get("PAYLASIMLI_PASS")
FINGERPRINT = os.environ.get("PAYLASIMLI_FINGERPRINT", "")

APP_ID = os.environ.get("APP_ID", "1174180")
PLATFORM = os.environ.get("PLATFORM", "steam").lower()
URUN_ID = int(os.environ.get("URUN_ID", "12"))

SUPABASE_URL = os.environ.get("SUPABASE_FUNCTION_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")

# ==========================================
# SELENIUM İLE GİRİŞ VE KOD ÇEKME
# ==========================================
def main():
    print(f"🚀 Başlatılıyor | Oyun: {APP_ID} | Platform: {PLATFORM}")

    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

    driver = webdriver.Chrome(options=opts)
    try:
        # 1. Ana sayfaya git
        driver.get(BASE)
        time.sleep(5)

        # 2. Formu JavaScript ile doldur (en garantili yöntem)
        print("Form dolduruluyor...")
        driver.execute_script("""
            let userInput = document.querySelector('input[name="username"]') || document.querySelector('input[type="text"]');
            if(userInput) {
                userInput.value = arguments[0];
                userInput.dispatchEvent(new Event('input', { bubbles: true }));
            }
            let passInput = document.querySelector('input[name="password"]') || document.querySelector('input[type="password"]');
            if(passInput) {
                passInput.value = arguments[1];
                passInput.dispatchEvent(new Event('input', { bubbles: true }));
            }
        """, USER, PASS)

        # 3. Giriş butonuna bas
        print("Giriş yapılıyor...")
        driver.execute_script("""
            let btn = document.querySelector('button[type="submit"]');
            if(btn) { btn.click(); } else { let form = document.querySelector('form'); if(form) form.submit(); }
        """)
        time.sleep(8)

        # 4. Giriş başarılı mı kontrol et
        if "login" in driver.current_url.lower() or driver.find_elements(By.CSS_SELECTOR, "input[type='password']"):
            print("❌ Giriş başarısız. Kullanıcı adı/şifre hatalı veya site engelliyor.")
            sys.exit(1)

        print("✅ Giriş başarılı, kod isteniyor...")

        # 5. Kodu çek (Selenium içinden fetch ile)
        endpoint = f"library/{APP_ID}/code" if PLATFORM == "steam" else f"library/{APP_ID}/{PLATFORM}-code"
        
        code_data = driver.execute_script(f"""
            return fetch('{BASE}{endpoint}', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{}})
            }}).then(res => res.json()).catch(err => ({{ error: err.toString() }}));
        """)

        print(f"Gelen yanıt: {code_data}")

        if not code_data or not code_data.get("code"):
            print(f"❌ Kod alınamadı. Mesaj: {code_data.get('message', 'Bilinmeyen hata')}")
            sys.exit(1)

        kod = code_data["code"]
        print(f"🎉 KOD ALINDI: {kod}")

        # 6. Supabase'e gönder
        if SUPABASE_URL and SUPABASE_KEY:
            g = requests.post(SUPABASE_URL, json={
                "urun_id": URUN_ID,
                "code": kod,
                "platform": PLATFORM,
                "remaining_time": int(code_data.get("remaining_time") or 30),
                "usage": code_data.get("usage"),
            }, headers={
                "Authorization": f"Bearer {SUPABASE_KEY}",
                "Content-Type": "application/json"
            }, timeout=30)
            print(f"Supabase'e gönderildi: {g.status_code}")
        else:
            print("⚠️ Supabase URL veya Key eksik.")

    except Exception as e:
        print(f"❌ Selenium Hatası: {e}")
        sys.exit(1)
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
