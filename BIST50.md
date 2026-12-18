# KrediLens · BIST 50

Ham veri, eğitim defterleri ve üretilen raporlar yerel çalışma paketindedir. Bu belgede ilgili dosya yolları referans olarak verilmiştir.

Panel (`reports_xu050/index.html`) · Rasyolar (`reports_xu050/metrics.csv`) · Kapsam ve bildirimler (`reports_xu050/universe.csv`) · JSON şeması (`reports_xu050/memo.schema.json`)

17 Aralık 2026 tarihli [KAP Endeksler](https://www.kap.org.tr/tr/Endeksler) listesinin yerel kopyası (`data/xu050/endeksler.pdf`) ile [şirket kodları](data/xu050/members.json) eşleştirildi. Seçilen [kaynak listesi](data/xu050/manifest.json) bildirim kimliklerini, tarihleri, sürümleri ve analizde kullanılan raporların içerik özetlerini saklar. Bu liste dört geçmiş döneme uygulandı. Geçmiş endeks üyeliğini temsil etmediği için geriye dönük model ölçümünde seçim yanlılığı doğurabilir. Düzeltmeler kesim tarihi itibarıyla bilinen sürümlerdir. Geçmişe dönük simülasyonda her açıklamanın fiili yayın zamanı gözetilmelidir.

## Kapsam

- 41 şirketin 2025/12, 2026/03, 2026/06 ve 2026/09 mali dönemlerine karşılık gelen 164 finansal raporu var. MAVI için fiili kapanışlar 2026/01, 04, 07 ve 10. TTKOM’un iki döneminde düzeltilmiş bildirim kullanılıyor.
- AKBNK, GARAN, HALKB, ISCTR, TSKB, VAKBN, YKBNK, TURSG ve EKGYO için genel şirket eşikleri uygulanmıyor. Bu kuruluşların 36 şirket-dönemi için finansal bildirim bağlantıları listeleniyor. KCHOL ve SAHOL’da grup içi finansal faaliyetler nedeniyle rasyo eşikleri kapalı.
- İlk pilotun `reports` dizini ayrı tutulur. ARCLK bu XU050 listesinde yer almıyor. İki çalışmanın ortak 16 raporu aynı ham dosyaları kullanıyor.
- Kapsam finansal rapor ve Türkçe ekiyle sınırlı. Faaliyet raporu ve özel durum açıklaması bu sürüme dahil edilmedi. Eşikler ve özetler Python ile üretiliyor. LLM eğitimi yapılmadı. Puan alanı boş, analist incelemesi zorunlu. Kurallar kredi kararı veya yatırım önerisi üretmez.

## Çalıştırma

PowerShell içinde proje dizininden çalıştırın. İlk komut önceki çıktıların tümünü çevrimdışı ve salt okunur biçimde yeniden doğrular. İkinci komut iki rapor setine ilişkin kabul testlerini çalıştırır.

```powershell
Set-Location -LiteralPath 'C:\Users\emrem\kredilens'
.\.venv\Scripts\python.exe -m kredilens.xu050 --check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Start-Process -FilePath .\reports_xu050\index.html
```

Çevrimdışı üretim için `python -m kredilens.xu050` çalıştırın. Bu komut üretilmiş dosyaları yeniler. Analist notlarını ayrı tutun. Temiz kurulumda Python 3.12 ile `requirements.txt` paketlerini yükleyip `python -m kredilens.xu050 --fetch` kullanın. Yalnızca eksik ham ekleri ve HTML bildirimlerini indirir. KAP istek sınırına ulaşılırsa bekler. Aynı komut kesintiden sonra kaldığı yerden devam eder. Kaynak adresi, seçili finansal içerik veya PDF özeti değişirse doğrulama durur. Güncel endeks veya kayan şirket listesini otomatik olarak yeniden seçmez.

Panel ve raporlar çevrimdışı açılır. PDF bağlantıları için `reports_xu050` ile `data/xu050/pdf` dizinlerini aynı proje altında tutun. CSV dosyaları UTF-8 BOM, noktalı virgül ayırıcı ve ondalık virgül kullanır. Paylar CSV ve JSON’da 0–1 ölçeğinde, panelde yüzde biçiminde yer alır. Para tutarları milyon TL, ham girdiler kendi rapor birimindedir. CSV’de boş, JSON’da null, panelde çizgi eksik veya tanımsız değeri gösterir.

## Hesaplar ve kanıtlar

| Gösterge | Kapsanan dönem | Yöntem |
| --- | ---: | --- |
| Cari oran | 164 | Dönen varlıklar / kısa vadeli yükümlülükler |
| Net işletme sermayesi | 164 | Dönen varlıklar eksi kısa vadeli yükümlülükler |
| Net finansal borç | 164 | Kısa vadeli borçlanmalar + uzun vadeli borcun cari kısmı + uzun vadeli borçlanmalar − nakit ve benzerleri |
| Kısa vadeli borç payı | 164 | İlk iki borç kaleminin toplam finansal borca oranı |
| Son 12 ay FAVÖK | 160 | Esas faaliyet kârından diğer faaliyet gelir ve giderlerinin net etkisi çıkarılır, amortisman ve itfa eklenir |
| Net borç / FAVÖK | 149 | Son 12 aylık FAVÖK pozitifse hesaplanır |
| Net döviz pozisyonu | 152 | Dönem ve şirkete göre seçilen dipnot satırının TL karşılığı |
| Faiz karşılama | 135 | Yıl başından itibaren esas faaliyet kârı / seçilen faiz gideri |

- Faiz paydası 16 kayıtta dipnot, 8 kayıtta belirli kredi veya leasing faizleri, 111 kayıtta nakit akış mutabakatındaki faiz gideri düzeltmesi. Son iki tür yaklaşık gösterilir ve tek başına yüksek öncelik oluşturmaz. Kalan 29 kayıtta karşılama boş. Toplam finansman gideri kullanılmadı.
- KAP sunum birimi TL, bin TL veya milyon TL olabilir. Karşılaştırma öncesi ayrı ayrı ölçeklenir. Borç satırı boşsa ancak açıklanan alt kalemlerin toplamı ilgili yükümlülük tutarına tam eşitse sıfır çıkarımı yapılır. Dayanaklar JSON içinde `source.reconciled_omissions` alanında saklanır.
- Ara dönemde önceki mali yılın FAVÖK’ü rapordaki katsayıyla taşınır, cari birikimli dönem eklenir ve aynı rapordaki karşılaştırmalı dönem düşülür. EREGL, BRSAN ve PGSUS için fonksiyonel para birimi nedeniyle ek endeksleme yapılmaz. Şirketin kendi FAVÖK tanımı farklı olabilir.
- [TOASO 2026/03, s. 11](https://www.kap.org.tr/tr/api/file/download/4028328d9d7b24c9019df9509d8d66f5#page=11) ve [CANTE 2026/09, s. 13](https://www.kap.org.tr/tr/api/file/download/4028328ca17e4f5d01a1c17beab62eaa#page=13) için basılı katsayı ile endekslerin oranı arasındaki fark 0,001 eşiğini aşıyor. BTCIM 2026/03 için katsayı metinden alınamadı. TRALT 2026/09 için konsolidasyon türü değişti. Bu dört kayıtta son 12 aylık hesap kapalıdır.
- Kaynakta döviz pozisyonunun tanımı ve korunma yöntemleri değişebilir. KCHOL, SAHOL ve TAVHL için doğrudan karşılaştırılabilir TL tutarı seçilmedi. Döviz değerleri otomatik risk sınıfına dönüştürülmedi.
- Her şirket-dönemde KAP tablo dönemleri, bilanço eşitliği ve ekte en az bir ana bilanço tutarı kontrol edilir. PDF’deki sayısal eşleşme tek başına kalem kimliğini doğrulamaz. KAP’tan alınan tutarlar başlıklı hücreye, PDF’den alınan tutarlar sayfa ve satıra bağlanır. Dipnot bölümleri metin aramasıyla seçilen inceleme adaylarıdır. Bir başlığın eşleşmemesi o riskin bulunmadığı anlamına gelmez.

## İnceleme kuralları

Cari oran veya tam dipnot verisinden hesaplanan faiz karşılama 1’in altındaysa, kaldıraç en az 4 ise, FAVÖK sıfır ya da negatifse veya denetçi görüşü olumlu dışındaki bir türdeyse öncelik verilir. Kısa vadeli borç payı en az %60, ilişkili taraf ticari alacak payı en az %50, negatif işletme nakit akışı ve 1’in altındaki yaklaşık faiz karşılama ek uyarı üretir. Sektörel kalibrasyon yapılmadı. Standart inceleme, düşük risk veya kredi onayı anlamına gelmez.

Öğretmen model için veri seti oluşturulurken bu taslaklar otomatik onaylı etiket sayılmamalıdır. Eğitim ve değerlendirmede şirket bazında ayrım yapılmalı, ilk pilotla yinelenen bildirimler tekilleştirilmelidir.
