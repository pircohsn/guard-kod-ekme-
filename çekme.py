import json
import time
import undetected_chromedriver as uc

def main():
    print("Tarayıcı başlatılıyor... Lütfen bekleyin.")
    
    # Tarayıcı ayarları
    options = uc.ChromeOptions()
    # options.add_argument('--headless') # Başlangıçta görünür olmalı, Cloudflare'i sen geçeceksin
    
    # Performance loglarını aç (Network trafiği için)
    options.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    
    driver = uc.Chrome(options=options, use_subprocess=True)
    
    # Network dinlemeyi başlat
    driver.execute_cdp_cmd("Network.enable", {})

    print("\n" + "="*50)
    print("TARAYICI AÇILDI!")
    print("1. Lütfen açılan tarayıcıda siteye giriş yapın.")
    print("2. Guard kodu almak istediğiniz oyunun sayfasına gidin ve kodu tetikleyin.")
    print("3. İşiniz bittiğinde bu terminale dönüp ENTER'a basın.")
    print("="*50 + "\n")
    
    # Siteye git
    driver.get("https://paylasimlihesap.com/")
    
    # Kullanıcının işini bitirmesini bekle
    input("İşlemleriniz bittiğinde ENTER'a basın...")

    print("Ağ trafiği analiz ediliyor, lütfen bekleyin...")
    
    # Logları çek
    logs = driver.get_log("performance")
    
    requests_map = {}
    
    for entry in logs:
        try:
            log = json.loads(entry["message"])["message"]
            
            if log["method"] == "Network.requestWillBeSent":
                req = log["params"]["request"]
                req_id = log["params"]["requestId"]
                
                # Sadece API isteklerini filtrele
                if any(x in req["url"] for x in ["/api/", "/login", "/auth", "/guard", "/library", "/account"]):
                    requests_map[req_id] = {
                        "url": req["url"],
                        "method": req["method"],
                        "headers": req.get("headers", {}),
                        "postData": req.get("postData"),
                    }
                    
            elif log["method"] == "Network.responseReceived":
                resp = log["params"]["response"]
                req_id = log["params"]["requestId"]
                
                if req_id in requests_map:
                    requests_map[req_id]["status"] = resp["status"]
                    requests_map[req_id]["response_headers"] = resp.get("headers", {})
                    
        except Exception as e:
            pass # Hatalı logları atla

    # Sonuçları kaydet
    output_file = "yakalanan_api.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(list(requests_map.values()), f, indent=4, ensure_ascii=False)
        
    print(f"\n✅ İşlem tamam! {len(requests_map)} adet API isteği '{output_file}' dosyasına kaydedildi.")
    
    driver.quit()

if __name__ == "__main__":
    main()