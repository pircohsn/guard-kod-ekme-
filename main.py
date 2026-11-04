name: Get Guard Code

on:
  workflow_dispatch:
    inputs:
      urun_id:
        description: "Site Ürün ID"
        required: true
        type: string
      appid:
        description: "Paylaşımlı Hesap App ID"
        required: true
        type: string
      platform:
        description: "Platform"
        required: true
        type: string
        default: "steam"

permissions:
  contents: read

jobs:
  fetch_code:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - uses: browser-actions/setup-chrome@latest
      - run: python -m pip install requests selenium
      - name: Paylaşımlı Hesap kodunu al ve Supabase'e yaz
        env:
          PAYLASIMLI_COOKIE: ${{ secrets.PAYLASIMLI_COOKIE }}
          PAYLASIMLI_USERNAME: ${{ secrets.PAYLASIMLI_USERNAME }}
          PAYLASIMLI_PASSWORD: ${{ secrets.PAYLASIMLI_PASSWORD }}
          PAYLASIMLI_USER: ${{ secrets.PAYLASIMLI_USER }}
          PAYLASIMLI_PASS: ${{ secrets.PAYLASIMLI_PASS }}
          PEAK_API_KEY: ${{ secrets.PEAK_API_KEY }}
          SUPABASE_URL: ${{ secrets.SUPABASE_URL }}
          SUPABASE_SERVICE_ROLE_KEY: ${{ secrets.SUPABASE_SERVICE_ROLE_KEY }}
          SUPABASE_SERVICE_KEY: ${{ secrets.SUPABASE_SERVICE_KEY }}
          URUN_ID: ${{ inputs.urun_id }}
          APP_ID: ${{ inputs.appid }}
          PLATFORM: ${{ inputs.platform }}
        run: python main.py
