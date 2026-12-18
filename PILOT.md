# KrediLens

Ham veri, eğitim defterleri ve üretilen raporlar yerel çalışma paketindedir. Bu belgede ilgili dosya yolları referans olarak verilmiştir.

**Sekiz dönemlik çalışma** · Yeni panel (`reports_xu050_8q/index.html`) · 328 öğretmen taslağı (`reports_xu050_8q/review.html`) · [Veri seti ve doğrulama](BIST50_8Q.md)

## Dört dönemlik sürüm

BIST 50 panelini aç (`reports_xu050/index.html`) · [Kapsam ve çalıştırma](BIST50.md) · 164 şirket-dönem rasyosu (`reports_xu050/metrics.csv`)

17 Aralık 2026 tarihli XU050 listesi için 41 şirketin dört dönemlik analizini ve dokuz finansal kuruluşun KAP bağlantılarını ayrı bir dizinde bulabilirsiniz.

## İlk beş şirketlik pilot

FROTO, TUPRS, EREGL, ARCLK ve SISE için 2025/12, 2026/03, 2026/06 ve 2026/09 konsolide KAP finansal raporlarını inceler. Çıktı, kredi analistinin gözden geçireceği bir taslaktır. İlk sürümde hesapları, bulguları ve özeti Python üretir. Model eğitimi, makine öğrenmesiyle risk puanı ve otomatik kredi kararı yoktur.

## Raporları açma

Özet tabloyu (`reports/index.html`) tarayıcıda açın. Şirket kodu en son rapora, dönem bağlantıları ilgili şirketin geçmiş raporlarına gider. Dipnot başlıklarını genişleterek kaynak satırlarını görebilirsiniz. Yerel sayfa bağlantıları için `reports` ile `data/pdf` klasörleri aynı proje içinde kalmalıdır. Raporları okumak için sunucu gerekmez.

- FROTO 2025/12 (`reports/FROTO-2025-12.html`) aynı bilançoda iki farklı FAVÖK tanımını karşılaştırmak için örnektir.
- ARCLK 2026/09 (`reports/ARCLK-2026-09.html`) cari oran, borç vadesi, faiz ve nakit akışı kontrollerini gösterir.
- Her kaydın yanında ham tablo hücrelerini ve PDF satırlarını içeren bir JSON ile dayanakları gösteren bir Markdown dosyası bulunur.

## Çalıştırma

Mevcut bilgisayarda PowerShell üzerinden aşağıdaki komutlar çalışır. Sanal ortamı etkinleştirmek gerekmez.

```powershell
.\.venv\Scripts\python.exe -m kredilens --check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Start-Process -FilePath .\reports\index.html
```

`--check` kaynakları tekrar ayrıştırır, JSON şemasını kontrol eder ve tüm üretilmiş dosyaları karşılaştırır. Ağ erişimi gerektirmez. Çıktıları değiştirmez. Raporları yeniden oluşturmak için `.\.venv\Scripts\python.exe -m kredilens` çalıştırın. Bu komut üretilen raporları yeniler. Analist düzeltmelerini ayrı bir dosyada tutun.

Yeni makinede Python 3.12 ve uv ile kurulum yapılabilir.

```powershell
uv venv --python 3.12
uv pip install -r requirements.txt
.\.venv\Scripts\python.exe -m kredilens --fetch
```

`--fetch` yalnızca [pilot listesinde](data/pilot.csv) bulunan eksik HTML ve PDF dosyalarını KAP’ın kamuya açık bildirim sayfalarından indirir. Ham yanıtlar `data/raw` içindedir. KAP ekinin başında sabit bir ikili başlık varsa uzunluk doğrulanır. Okunabilir PDF kopyaları `data/pdf` içine yazılır. İndirme için ağ bağlantısı gerekir. Gizli anahtar, harici LLM veya ücretli servis kullanılmaz.

## Veri sözleşmesi ve izlenebilirlik

- [kap.py](kredilens/kap.py) KAP etiketlerini kullanır. Şirket kodunu, raporlama dönemini, konsolidasyonu, bin TL birimini ve bilanço eşitliğini kontrol eder. Karşılaştırmalı gelir ve nakit akışı tutarlarını yalnızca cari raporun önceki ara dönem sütunundan alır.
- [notes.py](kredilens/notes.py) PDF sözcüklerini konumlarına göre sıralar. Borç vadeleri, döviz, ilişkili taraflar, TRİ/TRİK, dava karşılıkları ve denetçi açıklamaları için seçilmiş satırları çıkarır. TMS 29 ve faiz gideri ayrıca izlenir. PDF sayfası 1'den başlar. Satır numarası programın yeniden kurduğu sayfa düzenine aittir.
- [engine.py](kredilens/engine.py) ondalık aritmetikle hesap yapar. Kaynak tutarlar bin TL, `_try_m` ile bitenler milyon TL, `_share` ile bitenler 0–1 ölçeğindedir. Eşikler yuvarlanmamış değerlerle kontrol edilir. Sonuçlar JSON’da tutarlar için üç, oranlar için dört ondalıkla sunulur. Hesaplanamayan veri `null`, tabloda uzun çizgidir.
- [quality.py](kredilens/quality.py) raporları [JSON şemasına](data/memo.schema.json) göre doğrular. Kaynak alıntılarını, sayfaları ve oluşturulan metinlerle sayıları karşılaştırır. Bu mekanizma yalnızca kurallı sürümü doğrular. Yeni bir öğretmen modelinin serbest metnini otomatik onaylamaz.
- [Kaynak kilidi](data/sources.lock.json) şirket, dönem, seçilen KAP verileri, yayın bilgileri ve PDF özetinden oluşur. Dinamik HTML’nin tamamı ayrıca JSON içinde SHA-256 ile kayıtlıdır. Yeni bir rapor veya düzeltme gelirse mevcut kilidi topluca değiştirmeyin. Eski sürümü koruyun, kaynakları karşılaştırın ve yeni dönemi ayrı doğrulayın. Pilot sabit bir çalışma kümesidir. En son düzeltmeleri otomatik aramaz.

## Hesaplama tanımları

| Gösterge | Tanım |
| --- | --- |
| Cari oran | Dönen varlıklar / kısa vadeli yükümlülükler |
| Net işletme sermayesi | Dönen varlıklar − kısa vadeli yükümlülükler |
| Kısa vadeli finansal borç | Kısa vadeli borçlanmalar + uzun vadeli borçlanmaların kısa vadeli kısımları |
| Kısa vadeli borç payı | Kısa vadeli finansal borç / toplam finansal borç |
| Net finansal borç | Kısa ve uzun vadeli finansal borç toplamı − nakit ve nakit benzerleri |
| Pilot FAVÖK | Esas faaliyet kârı − diğer faaliyet gelirleri − işaretli diğer faaliyet giderleri + amortisman ve itfa |
| Net borç / FAVÖK | Konsolide net borç / son 12 aylık pilot FAVÖK. Pozitif olmayan paydada boş bırakılır |
| Faiz karşılama | Yıl başından beri esas faaliyet kârı / aynı dönem dipnottaki faiz gideri. Ereğli için banka ve kiralama faizleri toplanır |
| Döviz | İlgili şirketin net yabancı para pozisyonu tablosunun TL karşılığı. Türevlerin kapsama girişi şirkete göre değişebilir |
| İlişkili taraf payı | İlişkili taraflardan kısa vadeli ticari alacaklar / kısa vadeli ticari alacaklar |

Ara dönem son 12 ay hesabında önceki yılın yıllık FAVÖK’ü, güncel raporun 31 Aralık 2025 düzeltme katsayısıyla çarpılır. Mevcut rapordaki karşılaştırmalı ara dönem FAVÖK’ü çıkarılır ve cari ara dönem FAVÖK’ü eklenir. Ereğli’nin karşılaştırmalı tutarlarına ek endeksleme uygulanmadığı için katsayı 1’dir. Katsayı hassasiyeti, sonradan değişen sınıflandırmalar ve konsolidasyon kapsamı nedeniyle bu gösterge yaklaşık bir değerdir. Yıllık raporun yayın tarihi ara rapordan önce olmalıdır.

Ford Otosan’da şirketin düzeltilmiş kaldıraç hesabı ayrı gösterilir. 2026/09 raporunda şirket kendi tanımında tüketici finansmanı etkilerini ayrıştırır. 2025/12 korunma senaryosu ihracat anlaşması kapsamındaki krediler ile ihraç edilecek stokları net pozisyona ekler. Tüpraş ve Arçelik için şirketin açıkladığı ilave korunma sonrası satır okunur. Diğer kayıtlarda ek korunma sonucu boş kalır. Tutarlar nakit veya kesinleşmiş tahsilat sayılmaz.

## Pilotun sınırları

- Yıllık bağımsız denetim ve altı aylık sınırlı denetim ayrıdır. Mart ve eylül bildirimlerinde görüş yokluğu olumlu görüş sayılmaz. Şişecam’ın denetim metni bildirim HTML’sinden alınır.
- Cari oran ya da faiz karşılama 1’in altındaysa veya net borç / FAVÖK en az 4 ise `WATCHLIST` atanır. Diğer dönemler `REVIEW` olarak kalır. Kısa vadeli borç payı en az %60, ilişkili taraf payı en az %50 veya işletme nakit akışı negatifse ek uyarı üretilir. Bu eşikler deneysel olup sektör kalibrasyonu içermez. `risk_score_100` boştur.
- PDF tutar kontrolü, seçilmiş işaretli değerlerin ilk 18 sayfada birebir bulunmasını gerektirir. Aynı sayının bulunması tek başına doğru muhasebe anlamını kanıtlamaz. Tüm dipnotların içeriği, eksik açıklamalar, teminat tutarları ve dava sonuçları uzman tarafından incelenmelidir.
- Bu pilot yalnızca belirtilen 20 finansal bildirime ve eklerine göre sınandı. Faaliyet raporları, özel durum açıklamaları, canlı izleme, sektör karşılaştırması, mizan uyarlaması ve SFT henüz kapsam dışındadır. Dört dönemi aynı şirkete ait kayıtlar birlikte tutulmalı, gelecekteki değerlendirmede şirket ve yayın tarihi ayrımı yapılmalıdır.
- Pilotun bir sonraki adımı, finans analistinin alıntı ve iddia eşleşmelerini etiketlemesi ve eksik kritik riskleri ayrıca kaydetmesidir. Uzman incelemesi tamamlanmadan bu taslaklar eğitim etiketi sayılmamalıdır.
