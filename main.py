name: Get Guard Code

on:
  workflow_dispatch:
    inputs:
      urun_id:
        description: 'Site Ürün ID'
        required: false
        default: '12'
      appid:
        description: 'Steam App ID'
        required: false
        default: '1174180'
      platform:
        description: 'Platform'
        required: false
        default: 'steam'

jobs:
  fetch_code:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: pip install requests
      - name: Kodu al ve siteye gönder
        env:
          PAYLASIMLI_USER: ${{ secrets.PAYLASIMLI_USER }}
          PAYLASIMLI_PASS: ${{ secrets.PAYLASIMLI_PASS }}
          PAYLASIMLI_FINGERPRINT: ${{ secrets.PAYLASIMLI_FINGERPRINT }}
          # SUPABASE EDGE FUNCTION (Lovable webhook yerine)
          SUPABASE_FUNCTION_URL: "https://dcmqudwbotykavwfoemj.supabase.co/functions/v1/webhook-al"
          SUPABASE_SERVICE_KEY: ${{ secrets.SUPABASE_SERVICE_KEY }}
          URUN_ID: ${{ github.event.inputs.urun_id || '12' }}
          APP_ID: ${{ github.event.inputs.appid || '1174180' }}
          PLATFORM: ${{ github.event.inputs.platform || 'steam' }}
        run: python main.py
