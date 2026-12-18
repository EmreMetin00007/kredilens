# KrediLens · Sekiz dönem ve öğretmen taslakları

Ham veri, eğitim defterleri ve üretilen raporlar yerel çalışma paketindedir. Bu belgede ilgili dosya yolları referans olarak verilmiştir.

Panel (`reports_xu050_8q/index.html`) · Yorumları incele (`reports_xu050_8q/review.html`) · Tüm rasyolar (`reports_xu050_8q/metrics.csv`) · Kontrol listesi (`dataset_xu050/review.csv`)

## Araştırma kapsamı

17 Aralık 2026 tarihli KAP endeks listesindeki (`data/xu050/endeksler.pdf`) 50 üye için iki mali yılın toplam 400 şirket-dönemi izlenir. [KAP bildirim sorgusu](https://www.kap.org.tr/tr/bildirim-sorgu) ile 2025 takvim yılında yayımlanan finansal bildirimler ve kesim tarihine kadar tespit edilen düzeltmeler eşleştirildi. 41 şirketin 328 dönemine ait finansal raporlar ve Türkçe ekleri kullanıldı. Banka, sigorta ve GYO kapsamındaki dokuz şirketin 72 dönemi yalnızca bildirim listesinde. KCHOL ve SAHOL için grup faaliyetleri sebebiyle genel rasyo eşikleri uygulanmıyor.

| Kapsam | Mali kapanışlar |
| --- | --- |
| Genel | Aralık 2024, Mart, Haziran, Eylül ve Aralık 2025, Mart, Haziran ve Eylül 2026 |
| MAVI | Ocak, Nisan, Temmuz ve Ekim 2025 ile aynı ayların 2026 kapanışları |

Liste kesim tarihi itibarıyla sabittir. Geçmiş endeks üyelikleri yeniden kurulmadı. Seçim yanlılığı ve sonradan yapılan düzeltmeler sebebiyle bu veri doğrudan geçmiş performans testi için kullanılmamalı. Örneğin [SISE Eylül 2025 düzeltmesi](https://www.kap.org.tr/tr/Bildirim/1541081) Ocak 2026’da yayımlandı. Her raporun yayın tarihi ve varsa önceki bildirim kimlikleri saklanır.

- [Tarihli KAP sonuçları](data/xu050/archive_2025.json), [eski dönem kaynakları](data/xu050/history.lock.json) ve [son dört dönem](data/xu050/manifest.json) birleştirilir. Aynı bildirim iki kez kullanılamaz.
- [İlk sürümdeki hesap tanımları](BIST50.md) geçerlidir. Her ara döneme sadece o mali yılın hemen öncesindeki kapanış bağlanır. Birimler ayrı ayrı dönüştürülür. Kapsam değiştiğinde, karşılaştırma dayanağı eksik olduğunda veya kontrol edilen endeks oranı ile katsayı farkı 0,001’i aştığında son on iki ay hesabı kapatılır. Negatif veya sıfır FAVÖK için kaldıraç hesaplanmaz.
- [BIMAS örneğinde](https://www.kap.org.tr/tr/api/file/download/4028328c969f29550196b06296e05de2#page=10) iki endeks açıkça belirtilmişse katsayı Python ile hesaplanır. [PETKM Mart 2025](https://www.kap.org.tr/tr/api/file/download/4028328c969f29550196ae0c6b9945d8#page=13) için sayı biçimi belirsiz. [CVKMD Haziran 2025](https://www.kap.org.tr/tr/api/file/download/4028328c98455aeb0198affd46a20e8d#page=19) için endeksler ile yazılı katsayı tutarsız. Bu iki kayıtta ilgili hesaplar boş.
- Faiz karşılama için `pdf` dipnot, `pdf_partial` seçili kredi faizleri, `cashflow_adjustment` nakit akışı düzeltmesi anlamına gelir. Son iki değer yaklaşık olduğu için panelde ≈ ile gösterilir. [ASTOR Aralık 2024](https://www.kap.org.tr/tr/api/file/download/4028328c950ba8c601955b6150531f55#page=13) nakit akışında gelir ve gider birlikte yer alır. Bu kalem tek başına faiz gideri olarak kullanılmadı.
- Tutarlar milyon TL, ham değerler raporun sunum birimindedir. PDF alıntıları metinden otomatik seçilen aday satırlardır. Alıntının sayfa üzerinde yer alması, yorumun doğruluğunu veya tüm risklerin bulunduğunu garanti etmez. Kaynakta eksik bilgiler boş bırakılır.

## Öğretmen verisi

JSONL dosyalarını ve inceleme listesini birlikte indir (`KrediLens-XU050-8Q-taslak.zip`)

| Hesap veya doğrulama | 328 dönemde sonuç |
| --- | ---: |
| Cari oran, net işletme sermayesi, net finansal borç, kısa vadeli borç payı ve işletme nakit akışı | 328 |
| Son on iki aylık FAVÖK | 319 |
| Net borç / FAVÖK | 295 |
| Döviz pozisyonu için seçilen TL karşılığı | 304 |
| Faiz karşılama | 272 |
| İlişkili taraf ticari alacak payı | 278 |

Faiz karşılama için 32 kayıtta dipnot, 14 kayıtta kısmi faiz kalemi, 226 kayıtta nakit akış düzeltmesi kullanıldı. Kalan 56 kayıt boş. TRALT ve TRMET Mart 2026 raporlarında düzeltme tutarının düşük olması, yaklaşık faiz karşılama değerlerini olağan dışı yükseltiyor. Bu iki örnekte paydanın kapsamını özellikle kontrol edin. [TRALT nakit akışı, s. 7](https://www.kap.org.tr/tr/api/file/download/4028328d9d7b24c9019e2549632c754f#page=7) ve [TRMET nakit akışı, s. 7](https://www.kap.org.tr/tr/api/file/download/4028328c9e276fa9019e492172552b61#page=7) ilgili tutarları gösteriyor.

Bu oturumda Codex, şirket-dönem bazındaki hesap ve uyarıları inceleyerek her bildirim için bir inceleme konusu seçti ve Türkçe bir yorum yazdı. Önceki dört dönem (`data/xu050/teacher_2025.tsv`) ve son dört dönem (`data/xu050/teacher_2026.tsv`) için bu seçimler bildirim kimliğine bağlıdır. Sayılar, olumlu etkenler, sinyal, bulgular, kanıt bağlantıları ve özetin giriş cümlesi Python ile üretilir. Yorumlar dış model servisine gönderilmedi. Tüm örnekler taslaktır. Bağımsız uzman etiketi, tahsis kararı, temerrüt tahmini veya kalibre edilmiş kredi notu içermez.

| Dosya | Şirket | Örnek |
| --- | ---: | ---: |
| Eğitim (`dataset_xu050/train.jsonl`) | 33 | 264 |
| Doğrulama (`dataset_xu050/validation.jsonl`) | 4 | 32 |
| Test (`dataset_xu050/test.jsonl`) | 4 | 32 |

Şirketlerin sekiz dönemi bir arada tutulur. Bölüm listesi ve SHA-256 özetleri (`dataset_xu050/manifest.json`) dosyalardaki sürümü tanımlar. Bu ayrım geleceğe yönelik zamansal test yerine şirketler arası genelleme içindir. Tüm grup ilişkilerinin bağımsız olduğu varsayılamaz. İlk pilotları tekrar eğitime eklemeyin. Aynı bildirimlerin tekrarı ölçümü bozabilir.

JSONL satırları `system`, `user` ve `assistant` mesajlarından oluşur. Girdide KAP kalemleri, kesin veya açıkça yaklaşık olarak işaretlenen Python sonuçları, veri kısıtları ve seçilmiş dipnot satırları yer alır. Hedefte Credit Memo JSON, `review_focus`, kaynak kanıtı ve inceleme yorumu vardır. Puan `null`, `review_required` değeri `true` kalır. Mesaj içeriklerinin toplamı 15.000 UTF-8 baytla sınırlanır. Gerçek token uzunluğu eğitimde seçilecek model ve sohbet şablonuyla ayrıca ölçülmelidir.

Doğrulayıcı şema, dönem ve kaynak özetlerini, sayı ve alıntıları, öğretmen konusuna karşılık gelen kanıtı, mükerrer yorumları ve şirket ayrımını kontrol eder. Yazılı yorumlara ek sayısal değer girişi engellenir. Serbest metnin anlamı uzman onayı gerektirir. İnceleme listesini (`dataset_xu050/review.csv`) düzenlemeden önce ayrı bir yere kopyalayın. Yeniden üretim türetilmiş dosyaları günceller.

## Çalıştırma

Mevcut kurulumda proje dizininden çevrimdışı kontrol ve kabul testleri çalıştırılabilir.

```powershell
Set-Location -LiteralPath 'C:\Users\emrem\kredilens'
.\.venv\Scripts\python.exe -m kredilens.xu8 --check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Start-Process -FilePath .\reports_xu050_8q\index.html
```

Yeniden üretmek için `python -m kredilens.xu8`, eksik ham kaynakları almak için `python -m kredilens.xu8 --fetch` çalıştırılır. İlk pilot ve dört dönemlik panel ayrı dizinlerinde kalır. Yeni kurulumda Python 3.12 ve `requirements.txt` bağımlılıkları gerekir. Tüm testler eski pilotların da üretilmiş olmasını bekler. Yerel PDF bağlantıları için `reports_xu050_8q`, `data/xu050/pdf` ve `dataset_xu050` dizinlerini proje altında birlikte tutun.

Model ağırlıkları bu adımda eğitilmedi. Bu veri, etiket incelemesi ve bir öğretmen taslağına göre karşılaştırma yapmak içindir. Uzman onaylı bağımsız değerlendirme olmadan kredi performansı çıkarılamaz.
